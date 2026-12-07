"""Read every original in the historical tank and November 25 TC2 comparison."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import csv
import json

from .detector import Config
from .morphology import Morphology
from .replay import windows

LAB=Path("D:/Lab/raw/水塔实验")


def inventory(all_local=False):
    tank=LAB/"透明器件_水桶测试"/"阵列"/"2026-11-17"
    sea=LAB/"海试样件_电池标定"/"2026-11-25_角度距离对照"/"阵列"/"TC2_右前方"
    for p in sorted(tank.rglob("*.tdms")):
        yield p,f"tank_{p.parent.name.lower()}"
    for p in sorted(sea.rglob("*.tdms")):
        yield p,("sea_blank" if "空白背景" in str(p) else "sea_16V")
    if not all_local:
        return
    for p in sorted((sea.parent/"TC1").rglob("*.tdms")):
        group=("blank" if "背景" in str(p) else "8V" if any(part.lower()=="8v" for part in p.parts)
               else "high_label")
        yield p,f"sea25_TC1_{group}"
    root=sea.parents[2]/"2026-11-30_全角度扫描"/"阵列"
    for p in sorted(root.rglob("*.tdms")):
        device=p.relative_to(root).parts[0].split("_")[0]
        distance="3m" if any(s.startswith("3m") for s in p.relative_to(root).parts) else "1.6m"
        label="blank" if "背景" in p.parent.name else "16V"
        yield p,f"sea30_{device}_{distance}_{label}"


def audit(pair):
    path,label=pair
    cfg=Config()
    m=Morphology(cfg)
    n=0
    replay=windows(path,cfg)
    next(replay)
    pulses,dips,trains=[],[],[]
    assessed=0
    for t,x in replay:
        if t<=1.5:
            m.learn(x)
            n+=1
            continue
        if n:
            m.freeze()
            n=0
        status,events=m.step(x,t)
        assessed+=status["pulse"]=="assessed"
        for e in events:
            if e["kind"]=="synchronous_transient":
                pulses.append(e["start_s"])
            elif e["kind"]=="repeated_voltage_dips":
                dips.append(e["start_s"])
            elif e["kind"]=="synchronous_train":
                trains.append(e["start_s"])
    return dict(tag=path.stem,source=str(path),group=label,seconds=t,calibration_prefix_s=1.5,
                assessed_s=assessed*.1,pulse=len(pulses),dip=len(dips),train=len(trains),
                pulse_only_pattern=bool(pulses and not dips and not trains),
                pulse_times=json.dumps(pulses),dip_times=json.dumps(dips),train_times=json.dumps(trains))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--all-local",action="store_true")
    p.add_argument("--reuse",type=Path,help="Reuse identically configured rows keyed by original path")
    args=p.parse_args()
    cases=list(inventory(args.all_local))
    assert len(cases)==(248 if args.all_local else 63),(len(cases),"Unexpected inventory")
    cached={}
    if args.reuse:
        with args.reuse.open(encoding="utf-8-sig",newline="") as f:
            cached={(r["source"],r["group"]):r for r in csv.DictReader(f)}
    def get(pair):
        return cached.get((str(pair[0]),pair[1])) or audit(pair)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",newline="",encoding="utf-8-sig") as f, ThreadPoolExecutor(max_workers=3) as pool:
        writer=None
        for i,r in enumerate(pool.map(get,cases),1):
            if writer is None:
                writer=csv.DictWriter(f,fieldnames=r)
                writer.writeheader()
            writer.writerow(r)
            f.flush()
            if i%10==0 or i==len(cases):
                print(i,len(cases),flush=True)


if __name__=="__main__":
    main()
