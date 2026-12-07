"""Compare detector evidence on existing caches without pretending to replay raw data."""
import argparse
from pathlib import Path
import json
import re

import numpy as np
import pandas as pd


ROOT=Path(__file__).resolve().parents[2]
A=ROOT/"analysis"


def read_inventory(path):
    return json.loads(path.read_text("utf8"))


def spectrum(out):
    d=pd.read_csv(A/"audit_42k_cross_campaign/per_file_channel.csv",dtype={"day":str,"tag":str})
    d=d[d.clean].copy()
    d["baseline_rule"]=d.candidate.eq(True)
    d["profile_rule"]=d.channel.eq(6)&d.baseline_rule
    # Main peak in the scanned neighborhood must support the narrow-line claim.
    d["profile_peak_rule"]=(d.channel.eq(6)&d.robust_candidate.eq(True)&
                            d.dominant_peak_hz.between(42200,42260))
    d["line_with_neighbors"]=(d.robust_target_db.ge(4)&d.robust_side_db.ge(3)&
        d.robust_excess_db.ge(6)&(d.robust_target_db-d.robust_side_db).ge(3)&
        d.dominant_peak_hz.between(42200,42260))
    lo=d.group.str.contains(r"(?:/|^)8V",case=False,regex=True)
    near=d.group.str.contains("1.6m",regex=False)
    far=d.group.str.contains("4m",regex=False)
    d["class"]=np.select([d.blank,d.day.eq("11.30"),lo&near,lo&far],
                          ["independent_blank","angle_16V","weak_8V_1.6m","weak_8V_4m"],"other_11.25")
    rows=[]
    for key,g in d.groupby(["day","device","class","tag"]):
        g=g[g.assessed]
        c6=g[g.channel.eq(6)]
        rows.append(dict(zip(("day","device","class","tag"),key))|dict(
            any_assessed=not g.empty,profile_assessed=not c6.empty,any_narrow=g.baseline_rule.any(),
            ch6_narrow=c6.profile_rule.any(),ch6_peak=c6.profile_peak_rule.any(),
            ch6_co_gain=c6.line_with_neighbors.any(),narrow_channels=int(g.baseline_rule.sum())))
    f=pd.DataFrame(rows)
    f.to_csv(out/"spectral_file_audit.csv",index=False,encoding="utf-8-sig")
    r=[]
    for key,g in f.groupby(["day","device","class"]):
        r.append(dict(zip(("day","device","class"),key))|dict(files=len(g),any_eval=int(g.any_assessed.sum()),
                ch6_eval=int(g.profile_assessed.sum()),any_narrow=int(g.any_narrow.sum()),
                ch6_narrow=int(g.ch6_narrow.sum()),ch6_peak=int(g.ch6_peak.sum()),ch6_co_gain=int(g.ch6_co_gain.sum())))
    summary=pd.DataFrame(r)
    summary.to_csv(out/"spectral_group_audit.csv",index=False,encoding="utf-8-sig")
    print(summary.to_string(index=False))
    return f


def legacy_coverage():
    root=ROOT/"experiments"
    cases=[]
    def register(day,group,tag,evidence):
        cases.append(dict(day=day,group=group,tag=tag,evidence=evidence))
    for r in read_inventory(A/"battery_20261120/inventory.json"):
        register("20261120","battery",r["tag"],"42k_characterization")
    r24=read_inventory(A/"battery_narrowband_realtime_report_20261126/nov24_frozen_threshold.json")
    for tag in {r["tag"] for r in r24}:
        register("20261124","battery",tag,"historical_ch6_replay")
    for r in read_inventory(A/"seawater_tank_20261126/inventory.json"):
        register("20261126","seawater",r["tag"],"historical_spectral_cycle_audit")
    for batch in ("20260811","20260811_2"):
        for r in pd.read_csv(root/batch/"case_inventory.csv").itertuples():
            register("20260811","cathodic",f"{batch}:{r.case}","historical_cathodic_assay")
    for r in pd.read_csv(root/"20261117_needle/records.csv").itertuples():
        register("20261117","tank",re.split(r"[/\\]",r.source)[-1],"historical_pulse_audit")
    return cases


def pump(out):
    base=A/"pump_expanded_20261130"
    d=pd.read_csv(base/"predictions.csv",dtype={"date":str})
    d=d[d.branch.eq("clean_delta")]
    summary=[]
    for (day,tc),g in d.groupby(["date","detector"]):
        run=g[g.run.eq(1)]
        stop=g[g.run.eq(0)]
        summary.append(dict(day=day,device=tc,files=g.file.nunique(),units=g.unit.nunique(),
                 run_correct=int(run.prediction.sum()),n_run=len(run),
                 stop_correct=int((~stop.prediction).sum()),n_stop=len(stop)))
    pd.DataFrame(summary).to_csv(out/"pump_historical_holdout.csv",index=False,encoding="utf-8-sig")
    inventory=pd.read_csv(base/"inventory.csv",dtype={"date":str})
    scored=set(zip(d.date,d.file))
    return [dict(day=r.date,group="pump",tag=r.file,evidence=(
        "historical_leave_day_out" if (r.date,r.file) in scored else "inventory_not_scored"))
            for r in inventory.itertuples()]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    args=p.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=False)
    spectral=spectrum(out)
    records=legacy_coverage()+pump(out)
    records.extend(dict(day="2026"+r.day.replace(".",""),group="battery",tag=r.tag,
                        evidence="window_spectrum_cache") for r in spectral.itertuples())
    inventory30=pd.read_csv(A/"sea_angle_20261130/inventory_qc.csv")
    records.extend(dict(day="20261130",group="battery",tag=r.tag,evidence="3m_not_in_this_spectral_audit")
                   for r in inventory30[inventory30.distance.eq(3)].itertuples())
    f=pd.DataFrame(records)
    f.to_csv(out/"coverage_manifest.csv",index=False,encoding="utf-8-sig")
    print(f.groupby(["group","evidence"]).size().to_string())


if __name__=="__main__":
    main()
