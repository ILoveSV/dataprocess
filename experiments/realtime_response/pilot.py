"""Run a documented mixed-experiment development replay and tabulate rule hits."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import subprocess
import sys

from .pump import ROOT, train_v0


def cases():
    raw=Path("D:/Lab/raw/水塔实验")
    marine=raw/"海试样件_电池标定"
    paths={p.name[:14]:p for p in raw.rglob("*.tdms")}
    historical=Path("E:/Lab/raw")
    for d in ("11.12","8.11.2"):
        for p in (historical/d).rglob("*.tdms"):
            if "nottrans" not in str(p):
                paths[p.name[:14]]=p
    def case(group,tag,background=None,prefix=None,pump=False,until=None):
        return dict(group=group,tag=tag,file=str(paths[tag]),background=str(paths[background]) if background else None,
                    prefix=prefix,pump=pump,until=until)
    jobs=[case("battery_weak","20261120151736","20261120150823"),
          case("battery_weak","20261120154226","20261120150823"),
          case("independent_blank","20261120150341","20261120150823"),
          case("sea_high","20261125142357",prefix=2.5),
          case("sea_high","20261125143423",prefix=2.5),
          case("sea_angle","20261130160647","20261130160954"),
          case("independent_blank","20261130161013","20261130160954"),
          case("cathodic","20260811203210","20260811201213",until=45),
          case("independent_blank","20260811204107","20260811201213",until=45),
          case("pump_switch","20261112221636",prefix=15,pump=True,until=75),
          case("pump_powered_stop","20261112221116",prefix=15,pump=True,until=60)]
    assert marine.is_dir()
    for voltage,tag in [(15,"20261117155138"),(15,"20261117155804"),
                        (10,"20261117152843"),(10,"20261117153402")]:
        jobs.append(case(f"tank_{voltage}kv",tag,prefix=2))
    return jobs


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    model=args.out/"pump_tc2_20261111.json"
    train_v0(ROOT/"analysis/pump_comb_crossday_20261130/array_windows.csv",model,"20261111")
    jobs=cases()
    (args.out/"pilot_manifest.json").write_text(json.dumps(jobs,ensure_ascii=False,indent=2),encoding="utf8")
    def run(job):
        out=args.out/(job["tag"]+".jsonl")
        cmd=[sys.executable,"-m","experiments.realtime_response.replay",job["file"],"--output",str(out)]
        if job["background"]:
            cmd+=["--background",job["background"]]
        if job["prefix"]:
            cmd+=["--background-prefix",str(job["prefix"])]
        if job["pump"]:
            cmd+=["--pump-model",str(model),"--pump-stop-prefix",str(job["prefix"])]
        if job["until"]:
            cmd+=["--until",str(job["until"])]
        p=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,encoding="utf8",errors="replace")
        if p.returncode:
            return dict(group=job["group"],tag=job["tag"],error=p.stderr.strip())
        lines=[json.loads(line) for line in out.read_text("utf8").splitlines()]
        header,s=lines[0],lines[-1]
        quality=s["branch_status"]
        result=dict(group=job["group"],tag=job["tag"],seconds=s["replay_time_s"],scan_limit=header["scan_limit"])
        lookup={"synchronous_transient":"pulse","repeated_voltage_dips":"dip",
                "isolated_band_gain":"narrow","line_and_neighbors_gain":"co_gain",
                "peak_drift":"drift","peak_drift_with_energy_change":"drift_and_energy",
                "unknown_deviation":"unknown","pump_running_candidate":"pump",
                "candidate_band_gain":"scan_gain","candidate_band_loss":"scan_loss"}
        result.update({key:s["events"].get(event,0) for event,key in lookup.items()})
        result["ch6_isolated"]=sum(x.get("kind")=="isolated_band_gain" and x.get("channel")==6
                                   and x.get("status")=="rule_match" for x in lines)
        result["pump_assessed"]=quality.get("pump:run",0)+quality.get("pump:stop",0)
        return result
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows=[]
        for row in pool.map(run,jobs):
            rows.append(row)
            print(row,flush=True)
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (args.out/"by_file.csv").open("x",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    groups=defaultdict(list)
    for r in rows:
        if not r.get("error"):
            groups[r["group"]].append(r)
    with (args.out/"rule_hits.csv").open("x",encoding="utf-8-sig",newline="") as f:
        keys=["pulse","dip","narrow","co_gain","drift","drift_and_energy","unknown","pump"]
        writer=csv.writer(f)
        writer.writerow(["group","files","replay_seconds",*keys])
        for name,group in groups.items():
            n=len(group)
            cells=[f"{sum(r[k]>0 for r in group)}/{n}" for k in keys[:-1]]
            assessed=[r for r in group if r["pump_assessed"]]
            cells.append(f"{sum(r['pump']>0 for r in assessed)}/{len(assessed)}" if assessed else "not_assessed")
            writer.writerow([name,n,round(sum(r["seconds"] for r in group),2),*cells])
    if any(r.get("error") for r in rows):
        raise SystemExit(1)


if __name__=="__main__":
    main()
