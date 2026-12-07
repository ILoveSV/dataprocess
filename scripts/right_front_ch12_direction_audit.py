"""Audit CH1/2 front/back response and check other battery configurations."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile

from lab_raw_paths import resolve_raw_file
from haishi_20261125_battery_compare import NOMINAL
from right_front_array import DEST, OUT


def selection(n, slots):
    t = np.arange(n)*.1
    return [(t >= a-1e-9) & (t+.1 <= b+1e-9) for a,b in slots]


def main():
    inventory=json.loads((DEST/"inventory.json").read_text("utf8"))
    old=pd.read_csv(DEST/"42k_by_file_channel.csv",dtype={"tag":str})
    old=old[(old.channel==8)&~old.clean].set_index("tag")
    rows=[]
    for m in inventory:
        tag=m["tag"]
        r=old.loc[tag]
        with np.load(DEST/"cache"/f"{tag}.npz") as z:
            rms=z["rms"][:,[0,1,11]]
        slots=NOMINAL[:2]
        if r.reference=="CH8_DC":
            slots=((max(.6,r.switch0_s-2.8),r.switch0_s-.65),(r.switch0_s+.65,r.switch1_s-.65))
        a,b=selection(len(rms),slots)
        for j,c in enumerate((1,2,12)):
            pre,mid=np.quantile(rms[a,j],.9),np.quantile(rms[b,j],.9)
            rows.append(dict(tag=tag,device=m["device"],condition=m["condition"],blank=m["background"],
                             reference=r.reference,ch=c,pre_mV=pre*1000,mid_mV=mid*1000,
                             db=20*np.log10(mid/pre),fraction_100mV=np.mean(rms[b,j]>.1)))
    df=pd.DataFrame(rows)
    df.to_csv(OUT/"ch1_ch2_other_configurations.csv",index=False,encoding="utf-8-sig")
    print(df[~df.blank].groupby(["condition","ch"]).mid_mV.median().unstack().round(2).to_string())
    print(df[~df.blank].groupby(["condition","ch"]).db.median().unstack().round(2).to_string())
    ff=pd.read_csv(OUT/"per_record.csv",dtype={"tag":str})
    ff=ff[(ff.distance==1.6)&~ff.blank&ff.beta.isin([0,180])]
    rr=[]
    for r in ff.itertuples():
        with TdmsFile.open(resolve_raw_file(r.source)) as td:
            channels=td.groups()[0].channels()
            n=round(.1/channels[0].properties["wf_increment"])
            a,b=selection(int(r.seconds/.1),((max(.6,r.edge1-2.8),r.edge1-.65),
                                             (r.edge1+.65,r.edge2-.65)))
            pre,mid=np.flatnonzero(a),np.flatnonzero(b)
            for j in (0,1,11):
                base=np.median(channels[j][pre[0]*n:(pre[-1]+1)*n])
                raw=channels[j][mid[0]*n:(mid[-1]+1)*n]-base
                down=raw<-1
                rr.append(dict(tag=r.tag,beta=r.beta,ch=j+1,base_V=base,down_fraction=down.mean(),
                               down_events=int(down[0])+np.count_nonzero(~down[:-1]&down[1:]),
                               lower_p01_V=np.quantile(raw,.01),minimum_V=raw.min(),
                               strong_window_fraction=np.mean(raw.reshape(-1,n).std(1)>1),
                               trough_median_V=np.median(raw[down]) if down.any() else np.nan))
    raw=pd.DataFrame(rr)
    raw.to_csv(OUT/"ch1_ch2_front_back_raw.csv",index=False,encoding="utf-8-sig")
    print(raw.groupby(["beta","ch"])[list(raw.columns[3:])].median().round(4).to_string())
    p=DEST.parent/"battery_20261120"
    hist=[]
    for m in json.loads((p/"inventory.json").read_text("utf8")):
        with np.load(p/"cache"/f"{m['tag']}.npz") as z:
            rm=np.hypot(z["rms"][:,:2],z["slow"][:,:2])
        hist.append((m["group"],*rm.max(0)*1000))
    print(pd.DataFrame(hist,columns=["group","ch1_max_mV","ch2_max_mV"]).groupby("group").agg(["min","max"]).round(3).to_string())
    p=DEST.parent/"smu_comprehensive_20261124"/"haishi_multichannel"/"cache"
    if p.is_dir():
        hist=[]
        for f in p.glob("*.npz"):
            meta=json.loads(f.with_suffix(".json").read_text("utf8"))
            with np.load(f) as z:
                hist.append((meta["detector"],meta["condition"],*z["rms"][:,:2].max(0)*1000))
        if hist:
            print(pd.DataFrame(hist,columns=["device","condition","ch1","ch2"]).groupby(["device","condition"]).max().round(2).to_string())


if __name__=="__main__":
    main()
