"""Read-only source-meter battery audit using the established SMU methods."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import lombscargle

from shape_plots import plt
from smu_causal_replay import replay
from smu_feature_study import OUT as HISTORICAL, read_record, time_bins
from smu_local_projection import plateau_score, project_windows, pulse_holdout


WIDTH = .1
FREQUENCY = 50.


def measured_peak(t,x):
    use = t>=max(0,t[-1]-5.)
    tt = t[use]-t[use][0]
    y = x[use]
    if len(y)<16 or np.ptp(y)==0:
        return np.nan
    f = np.arange(.2,100.001,.05)
    p = lombscargle(tt,y,2*np.pi*f,normalize=True,floating_mean=True)
    return float(f[np.argmax(p)])


def extract(path, threshold):
    t,x,v,q = read_record(path)
    if not q["sequential_point_within_repeat"] or not q["repeat_start_point_one"]:
        raise ValueError("Point index is inconsistent within Repeat blocks")
    bt,level,a50,noise,n = project_windows(t,x,WIDTH,FREQUENCY)
    wt,raw_mean,raw_rms,_ = time_bins(t,x,WIDTH)
    np.testing.assert_allclose(bt,wt)
    first = noise[(bt<1)&np.isfinite(noise)]
    base = float(np.median(first)) if len(first)>=3 else np.nan
    usable = np.isfinite(base) and base>0
    ref, ratio, labels, events = replay(bt,noise,threshold) if usable else (
        np.nan,np.full_like(noise,np.nan),np.full_like(noise,np.nan),[])
    plateaus = [(h,s) for h in (8.,9.,10.) if t[-1]>=h
                if (s := plateau_score(bt,noise,end=h)) is not None]
    pulse, matches = pulse_holdout(bt,level) if t[-1]>=30 and np.isfinite(level).any() else ({},[])
    # Pair only completed activity intervals; the absence of a fall is not an OFF event.
    lengths = [b["time_s"]-a["time_s"] for a,b in zip(events,events[1:])
               if a["active"] and not b["active"]]
    stats = dict(q, file=str(path), group=path.parent.name, terminal_ls_peak_hz=measured_peak(t,x),
                 projection_valid_fraction=np.isfinite(noise).mean(), initial_supported_windows=len(first),
                 initial_residual_rms_na=ref, n_entries=sum(e["active"] for e in events),
                 n_exits=sum(not e["active"] for e in events), activity_lengths_s=";".join(f"{s:.2f}" for s in lengths),
                 pulse_period_s=pulse.get("period_from_first3_s"), pulse_predictions=pulse.get("n_test"),
                 pulse_matches=pulse.get("matched"), threshold_status="historical_threshold" if usable else "no_initial_reference")
    windows = pd.DataFrame(dict(file=str(path),time_center_s=bt,n=n,raw_mean_na=raw_mean,raw_rms_na=raw_rms,
                                offset_na=level,fit50_peak_na=a50,residual_rms_na=noise,ratio=ratio,state=labels))
    return stats,windows,events,plateaus,matches,(t,x,bt,level,a50,noise,events)


def draw(path,trace,out):
    t,x,bt,level,a50,noise,events = trace
    fig,axes = plt.subplots(3,1,figsize=(10.65,5.8),sharex=True,layout="constrained")
    for ax,y,label,color in zip(axes,(x,level,noise),("原始电流（nA）","局部慢电平（nA）","残差 RMS（nA）"),
                               ("#496b80","#4d7162","#a0513a")):
        ax.plot(t if ax is axes[0] else bt,y,"." if ax is axes[0] else "-",color=color,lw=.85,ms=1.7)
        ax.set_ylabel(label)
        ax.grid(alpha=.16)
        for e in events:
            ax.axvline(e["time_s"],color="#368394" if e["active"] else "#78614c",lw=.75,ls="--")
    axes[1].plot(bt,a50,color="#7e8176",lw=.7,label="约 50 Hz 拟合幅值")
    axes[1].legend(frameon=False,fontsize=8)
    axes[2].set_xlabel("文件内真实时间（s）")
    fig.suptitle(f"{path.parent.name} / {path.name}｜虚线为历史阈值触发，不是开关日志",fontsize=13)
    fig.savefig(out,dpi=155)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path,help="One source-meter CSV or a directory of source-meter CSVs")
    parser.add_argument("--out",required=True,type=Path)
    args = parser.parse_args()
    paths = sorted(args.source.rglob("*.csv")) if args.source.is_dir() else [args.source]
    if not paths or not all(p.is_file() for p in paths):
        parser.error(f"Source CSV unavailable: {args.source}")
    args.out.mkdir(parents=True,exist_ok=True)
    incoming = {p.resolve() for p in paths}
    if any((args.out/name).resolve() in incoming for name in ("files.csv","windows.csv","events.csv","plateaus.csv","pulses.csv")):
        parser.error("Output would replace an input CSV")
    cfg = json.loads((HISTORICAL/"causal_replay_config.json").read_text("utf-8"))
    threshold = cfg["threshold_on"]
    results, windows, events, phases, pulses = [],[],[],[],[]
    shown = set()
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    for path in paths:
        row,w,e,s,m,trace = extract(path,threshold)
        results.append(row); windows.append(w)
        events.extend(dict(file=str(path),**r) for r in e)
        phases.extend(dict(file=str(path),horizon_s=h,**r) for h,r in s)
        pulses.extend(dict(file=str(path),**r) for r in m)
        kind = "long" if row["duration_s"]>=30 else "short"
        if kind not in shown:
            draw(path,trace,args.out/f"example_{kind}.png")
            shown.add(kind)
    frame = pd.DataFrame(results)
    for name,table in [("files",frame),("windows",pd.concat(windows)),("events",pd.DataFrame(events)),
                       ("plateaus",pd.DataFrame(phases)),("pulses",pd.DataFrame(pulses))]:
        table.to_csv(args.out/f"{name}.csv",index=False,encoding="utf-8-sig")
    print(frame[["group","duration_s","dt_median_ms","terminal_ls_peak_hz","n_entries","n_exits",
                 "activity_lengths_s","pulse_matches","pulse_predictions"]].round(3).to_string(index=False))


if __name__=="__main__":
    main()
