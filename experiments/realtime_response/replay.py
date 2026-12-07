"""Read one TDMS in acquisition order and write spectral events as JSONL."""
import argparse
from collections import Counter, deque
from dataclasses import asdict
from itertools import chain
from pathlib import Path
import json
import math
import re

import numpy as np
from nptdms import TdmsFile

from .detector import Config, SpectralChange
from .morphology import Morphology
from .episodes import PulseActivity, SpectralEpisodes
from .maw import MawQC
from .live_tdms import live_windows
from .time_trends import TimeTrends


def describe_chassis(names):
    serials=sorted({m.upper() for name in names
                    for m in re.findall(r"cDAQ[^-/]*-([a-z0-9]+)Mod",name,re.I)})
    known={"1855C19":"TC1","1B5105D":"TC2"}
    return "、".join(f"{known[s]}（{s}）" if s in known else s for s in serials)


def windows(path, cfg, expected_names=None):
    with TdmsFile.open(path) as td:
        group, = td.groups()
        chs = group.channels()
        names = [c.properties.get("NI_ChannelName",c.name) for c in chs]
        if not chs or len({len(c) for c in chs})!=1:
            raise ValueError("Missing or uneven TDMS channels")
        if expected_names is not None and names!=expected_names:
            a,b=describe_chassis(expected_names),describe_chassis(names)
            if a and b and a!=b:
                raise ValueError(f"背景采集箱不匹配：采集记录为 {a}，背景记录为 {b}。请选择同设备、同布置的背景，或使用记录内已确认的静段。")
            if len(names)==len(expected_names) and sorted(names)==sorted(expected_names):
                raise ValueError("两份 TDMS 包含相同物理通道，但排列顺序不同。当前不自动重排，请选用通道顺序一致的背景。")
            pos=next((i for i,(x,y) in enumerate(zip(expected_names,names),1) if x!=y),None)
            detail=f"第 {pos} 路：采集 {expected_names[pos-1]}，背景 {names[pos-1]}" if pos else f"采集 {len(expected_names)} 路，背景 {len(names)} 路"
            raise ValueError(f"背景物理通道不匹配（{detail}）。请选择通道身份和顺序一致的背景。")
        ref=chs[0].properties.get("wf_start_time")
        if ref is None or any(c.properties.get("wf_start_time")!=ref
             or c.properties.get("wf_start_offset")!=0
             or not np.isclose(c.properties.get("wf_increment",0),1/cfg.fs,rtol=1e-9,atol=0)
             or c.properties.get("unit_string","").lower()!="volts" for c in chs):
            raise ValueError("Expected shared time axis and 400 kSa/s voltages")
        if td.file_status.incomplete_final_segment or td.file_status.channel_statuses:
            raise ValueError("Incomplete TDMS segment")
        yield names
        n=round(cfg.window_s*cfg.fs)
        queues=[deque() for _ in chs]
        used=[0]*len(chs)
        got=[0]*len(chs)
        step=0
        for chunk in td.data_chunks():
            for i,c in enumerate(chs):
                data=chunk[group.name][c.name]
                a=data[:]
                if not len(a):
                    continue
                if data.offset != got[i]:
                    raise ValueError(f"Noncontiguous chunk for {c.name}")
                got[i]+=len(a)
                queues[i].append(a)
            while all(a-b>=n for a,b in zip(got,used)):
                block=np.empty((len(chs),n))
                for i,q in enumerate(queues):
                    pos=0
                    while pos<n:
                        a=q.popleft()
                        k=min(n-pos,len(a))
                        block[i,pos:pos+k]=a[:k]
                        if k<len(a):
                            q.appendleft(a[k:])
                        pos+=k
                    used[i]+=n
                step+=1
                yield step*n/cfg.fs,block
        if got!=[len(c) for c in chs]:
            raise ValueError("Incomplete channel samples")


def replay_frames(input_path, *, background=None, background_prefix=None, pump_model=None,
                  pump_stop_prefix=None, until=None, ch6_profile=False, reference_limit=None, cancelled=None,
                  follow=False, live_idle_timeout=None, source_status=None, spectrum_sink=None, time_trends=False,
                  reference_progress=None):
    """Yield header, calibration progress, closed windows, and final summary."""
    for n in (background_prefix,pump_stop_prefix,until,reference_limit):
        if n is not None and (not math.isfinite(n) or n<=0):
            raise ValueError("Time arguments must be finite and positive")
    if background and background_prefix is not None:
        raise ValueError("Choose one background source")
    if background and Path(background).resolve()==Path(input_path).resolve():
        raise ValueError("Use a different calibration file or a known background prefix")
    if pump_stop_prefix is not None and (not pump_model or pump_stop_prefix<10 or pump_stop_prefix%5):
        raise ValueError("Pump STOP calibration requires a model and at least two full 5 s blocks")
    cfg=Config(ch6_profile=ch6_profile)
    engine, morphology, maw = SpectralChange(cfg), Morphology(cfg), MawQC(cfg.window_s)
    trend=TimeTrends(cfg.fs,cfg.window_s) if time_trends else None
    activity=PulseActivity()
    episodes=SpectralEpisodes(cfg.scan_band_hz,cfg.scan_from_hz,window_s=cfg.window_s)
    if follow:
        duration=None
        series=live_windows(input_path,cfg,cancelled=cancelled,status=source_status,idle_timeout=live_idle_timeout)
    else:
        with TdmsFile.open(input_path) as td:
            duration=len(td.groups()[0].channels()[0])/cfg.fs
        series=windows(input_path,cfg)
    names=next(series)
    pump=None
    if pump_model:
        from .pump import Pump
        pump=Pump(pump_model,names)
    yield dict(record="header",version="response-v0.5",config=asdict(cfg),input=str(input_path),
               background=str(background) if background else None,background_prefix=background_prefix,
               duration_s=duration,channels=names,follow=follow,pump_profile=str(pump_model) if pump else None,
               pump_stop_prefix=pump_stop_prefix,reference_limit=reference_limit)
    first=[]
    latest=[0.]
    cal_series=None
    if background:
        cal_series=windows(background,cfg,names)
        next(cal_series)
    elif background_prefix is not None:
        cal_series=series
    if cal_series is not None:
        limit=background_prefix if not background else reference_limit
        progress=reference_progress if background and limit is None else None
        if progress:
            with TdmsFile.open(background) as td:
                total=len(td.groups()[0].channels()[0])/cfg.fs
            progress(0.,total)

        def learn():
            for t,block in cal_series:
                if cancelled and cancelled():
                    raise InterruptedError("Replay cancelled")
                if limit is not None and t>limit+1e-9:
                    if cal_series is series and t-cfg.window_s>=limit-1e-9:
                        first.append((t,block))
                    return
                latest[0]=t
                if progress and round(t/cfg.window_s)%10==0:
                    progress(t,total)
                if cal_series is series and pump_stop_prefix and t<=pump_stop_prefix:
                    pump.step(block,t,calibration=True)
                morphology.learn(block)
                maw.step(block,t,learn=True)
                yield block
        engine.calibrate(learn())
        if cal_series is not series:
            cal_series.close()
        elif background_prefix>latest[0]+cfg.window_s+1e-9:
            raise ValueError("The requested known background prefix exceeds the record")
    morphology.freeze()
    maw.freeze()
    yield dict(record="reference",seconds=latest[0],channel_count=len(engine.baseline or {}),
               channels=[n+1 for n in (engine.baseline or {})], scan_limit=engine.scan_limit,
               maw_channels=[i+1 for i,r in enumerate(maw.center) if np.isfinite(r).all()]
               if maw.center is not None else [],maw_reference=maw.reference_values())
    counts,quality,branch_quality=Counter(),Counter(),Counter()
    seen=0
    pump_frozen=False
    pump_state="calibrating" if pump and pump_stop_prefix else "not_assessed"
    last_morph={}
    last_t=0.
    for t,block in chain(first,series):
        if until is not None and t>until+1e-9:
            break
        seen+=1
        last_t=t
        background_qc=maw.step(block,t)
        status,ev=engine.step(block,t,spectrum_sink=spectrum_sink)
        quality.update(status)
        explained=[c+1 for c,kind,k in engine.active if k==-1 and kind!="peak_drift"]
        available,morph=morphology.step(block,t,explained)
        branch_quality.update(f"{k}:{v}" for k,v in available.items())
        ev.extend(dict(**e,status="rule_match",source="undetermined") for e in morph)
        pulses=[e["start_s"] for e in morph if e["kind"]=="synchronous_transient"]
        if available["pulse"]=="assessed":
            ev.extend(dict(**e,status="rule_match",source="undetermined") for e in activity.step(t,pulses))
        else:
            activity=PulseActivity()
        for item in morph:
            last_morph[item["kind"]]=item
        eps=episodes.step(t,engine.active)
        counts["spectral_episode"]+=len(eps)
        if pump and pump_stop_prefix:
            cal=t<=pump_stop_prefix
            if not cal and not pump_frozen:
                pump.freeze()
                pump_frozen=True
            state,event=pump.step(block,t,calibration=cal)
            if state:
                pump_state=state
                branch_quality["pump:"+state]+=1
            if event:
                ev.append(dict(**event,status="rule_match",source="undetermined"))
        counts.update(e["kind"] for e in ev if e["status"]!="release")
        active_keys={}
        for (ch,kind,k),v in engine.active.items():
            if k==-1:
                active_keys.setdefault(kind,[]).append(ch+1)
        yield dict(record="window",end_s=t,quality=maw.qc,maw=background_qc,
                   **({"time_trends":trend.step(block,t,background_qc)} if trend else {}),
                   bands=engine.last_target,spectral_status=status,spectral_active=active_keys,
                   morphology=available,last_morph=last_morph.copy(),pulse_active=activity.on,
                   dip_active=[c+1 for c,history in morphology.dips.items() if len(history)>=2],
                   pump=pump_state,pump_metrics=pump.last_features if pump else None,events=ev,episodes=eps)
    series.close()
    eps=episodes.flush()
    counts["spectral_episode"]+=len(eps)
    if not pump or not pump_stop_prefix:
        branch_quality["pump:not_assessed"]+=1
    yield dict(record="summary",status=dict(quality),events=dict(counts),branch_status=dict(branch_quality),
               end_s=last_t,replay_time_s=round(seen*cfg.window_s,6),episodes=eps)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path)
    options=parser.add_mutually_exclusive_group()
    options.add_argument("--background",type=Path,help="Independent known background")
    options.add_argument("--background-prefix",type=float,help="Known background prefix in seconds; not inferred")
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--pump-model",type=Path)
    parser.add_argument("--pump-stop-prefix",type=float,help="Documented powered STOP prefix, in seconds")
    parser.add_argument("--until",type=float,help="Optional replay limit in seconds")
    parser.add_argument("--reference-limit",type=float,help="Limit the known independent background to this many seconds")
    parser.add_argument("--follow",action="store_true",help="Read only confirmed segments from a growing TDMS")
    parser.add_argument("--live-idle-timeout",type=float,help="For controlled tests only: finish after this much source silence")
    parser.add_argument("--telemetry",action="store_true",help="Include per-window M/A/W and other dashboard telemetry")
    parser.add_argument("--ch6-profile",action="store_true",help="Also monitor the calibrated CH6 42 kHz response profile")
    args=parser.parse_args()
    keep={k:v for k,v in vars(args).items() if k not in ("input","output","telemetry")}
    steps=replay_frames(args.input,**keep)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    if args.output.exists():
        parser.error("Output already exists; choose a new path")
    with args.output.open("x",encoding="utf8") as f:
        def write(row):
            f.write(json.dumps(row,allow_nan=False)+"\n")
        header=next(steps)
        if not args.follow:
            ref=next(steps)
            header.update(calibrated_channels=ref["channels"],scan_limit=ref["scan_limit"],
                          maw_calibrated_channels=ref["maw_channels"])
        write(header)
        if args.follow:
            f.flush()
        for item in steps:
            for event in item.get("events",[]) if item["record"]=="window" else []:
                write(dict(record="event",**event))
            for ep in item.get("episodes",[]):
                write(dict(record="episode",**ep))
            if item["record"]=="window" and args.pump_stop_prefix and round(item["end_s"]*10)%50==0:
                write(dict(record="pump_window",end_s=item["end_s"],state=item["pump"]))
            if item["record"] in ("summary","reference") or args.telemetry:
                write(item)
            if args.follow:
                f.flush()
    print(args.output)


if __name__=="__main__":
    main()
