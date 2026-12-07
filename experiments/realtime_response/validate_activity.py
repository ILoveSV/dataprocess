"""Check pulse activity timing at 3 m and audit other experiments as controls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path

from .detector import Config
from .episodes import PulseActivity
from .morphology import Morphology
from .replay import windows

SEA=Path("D:/Lab/raw/水塔实验/海试样件_电池标定")


def inventory(independent_3m=False):
    root=SEA/"2026-11-30_全角度扫描"/"阵列"
    for device in sorted(root.iterdir()):
        files=[p for p in sorted(device.rglob("*.tdms"))
               if any(piece.startswith("3m") for piece in p.parts)]
        refs=[p for p in files if "背景" in p.parent.name]
        for p in files:
            bg=next(q for q in refs if p!=q) if independent_3m else None
            yield p,bg,"sea_3m_blank" if p in refs else "sea_3m_excited",None
    if independent_3m:
        return
    for batch in ("2026-11-20_正面侧面","2026-11-24_电压对照"):
        device_root=SEA/batch/"阵列"
        for device in sorted(p for p in device_root.iterdir() if p.is_dir()):
            tdms=sorted(device.rglob("*.tdms"))
            refs=[p for p in tdms if p.parent.name in ("空白背景","403背景2m")]
            for p in tdms:
                others=[q for q in refs if q!=p]
                if others:
                    yield p,others[0],batch[:10]+("_blank" if p in refs else "_battery"),None
    root=Path("E:/Lab/raw/8.11.2")
    bg=list((root/"bkg").glob("*.tdms"))
    bg2=list((root/"bkg2").glob("*.tdms"))
    if bg and bg2:
        for p in sorted(root.rglob("*.tdms")):
            if "nottrans" in str(p):
                continue
            yield p,bg2[0] if p==bg[0] else bg[0],(
                "cathodic_blank" if p.parent.name.startswith("bkg") else "cathodic_control"),45.


def audit(case):
    path,bg,group,limit=case
    cfg=Config()
    detector=Morphology(cfg)
    activity=PulseActivity()
    stream=windows(path,cfg)
    names=next(stream)
    if bg:
        refs=windows(bg,cfg,names)
        next(refs)
        for t,x in refs:
            if t>5.:
                break
            detector.learn(x)
        detector.freeze()
        refs.close()
    starts,ends,pulse=[],[],[]
    judged=0
    for t,x in stream:
        if limit and t>limit:
            break
        if bg is None and t<=1.5:
            detector.learn(x)
            continue
        if detector.ref is None:
            detector.freeze()
        status,e=detector.step(x,t)
        if status["pulse"]!="assessed":
            activity=PulseActivity()
            continue
        judged+=1
        hits=[r["start_s"] for r in e if r["kind"]=="synchronous_transient"]
        pulse.extend(hits)
        for r in activity.step(t,hits):
            (starts if r["kind"]=="pulse_activity_start" else ends).append(r)
    # Nominal, fixed interval, not fitted against the test detections.
    early=sum(p<4 for p in pulse)
    mid=sum(4<=p<10 for p in pulse)
    late=sum(10<=p<14 for p in pulse)
    return dict(group=group,source=str(path),background=str(bg) if bg else "startup first 1.5 s",
                evaluated_s=round(judged*.1,3),pulse_clusters=len(pulse),starts=len(starts),ends=len(ends),
                before_4s=early,between_4_10s=mid,between_10_14s=late,
                first_s=starts[0]["start_s"] if starts else None,
                confirmed_s=starts[0]["confirmed_s"] if starts else None,
                last_pulse_first_episode=ends[0]["last_pulse_s"] if ends else None,
                first_release_s=ends[0]["confirmed_s"] if ends else None,
                events_json=json.dumps({"starts":starts,"ends":ends,"pulse_clusters":pulse}))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--three-meter-independent",action="store_true")
    args=p.parse_args()
    args.output.parent.mkdir(exist_ok=True,parents=True)
    with args.output.open("x",encoding="utf-8-sig",newline="") as f, ThreadPoolExecutor(max_workers=3) as pool:
        writer=None
        for i,r in enumerate(pool.map(audit,inventory(args.three_meter_independent)),1):
            if writer is None:
                writer=csv.DictWriter(f,fieldnames=r)
                writer.writeheader()
            writer.writerow(r)
            f.flush()
            if i%10==0:
                print("Files complete",i,flush=True)


if __name__=="__main__":
    main()
