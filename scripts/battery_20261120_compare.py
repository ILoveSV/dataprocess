"""Compare battery orientation and same-chassis archived voltage backgrounds."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import fft, signal
from nptdms import TdmsFile
from battery_20261120_test import OUT, fit
from battery_20261120_extract import BANDS

BASE=OUT.parents[1]
GOOD=np.array([1,2,3,4,5,6,7,9,10,12])-1


def snapshot(p):
    fs=400000
    a,b=2*fs,12*fs
    with TdmsFile.open(p) as f:
        g,=f.groups()
        assert g.channels()[7].name.endswith("1B5105DMod2/ai3")
        assert all(abs(c.properties["wf_increment"]-1/fs)<1e-12 for c in g.channels())
        parts=[]
        got=0
        for chunk in f.data_chunks():
            cs=chunk[g.name].channels()
            n=len(cs[0])
            if got+n>a and got<b:
                lo,hi=max(0,a-got),min(n,b-got)
                parts.append(np.stack([c[lo:hi] for c in cs]))
            got+=n
            if got>=b:break
    x=np.concatenate(parts,axis=1).reshape(12,100,40000)
    assert np.isfinite(x).all()
    vc=x.mean(2).T
    r=(x.reshape(12,100,100,400).var(-1).mean(2)**.5).T
    ps=abs(fft.rfft((x-x.mean(-1,keepdims=True))*np.hanning(40001)[:-1],
                   axis=-1,workers=3))**2
    bp=np.stack([ps[:,:,lo//10:hi//10].sum(-1).T for lo,hi in BANDS],axis=-1)
    return vc,r,bp


def measures(dc,rms,bp):
    t=(np.arange(len(dc))+.5)/10
    amp=abs(fit(dc,t,.1))*1e6
    result=dict(ch8_dc_v=np.median(dc[:,7]), ch8_period_uv=amp[7],
                ordinary_period_uv=np.median(amp[GOOD]))
    if rms is not None:
        result["ordinary_rms_mv"]=1e3*np.median(np.median(rms[:,GOOD],axis=0))
    if bp is not None:
        for i,(l,h) in enumerate(BANDS[:5]):
            # Convert from unnormalized one-sided FFT power to integrated V^2.
            factor=2*10/(400000*np.dot(np.hanning(40001)[:-1],np.hanning(40001)[:-1]))
            result[f"band_{l}_{h}_db_v2"]=10*np.log10(np.median(np.median(bp[:,GOOD,i],axis=0))*factor)
    return result


def cadence(v):
    x=v[:,7]*1000
    step=np.array([x[i:i+3].mean()-x[i-3:i].mean() for i in range(3,len(x)-2)])
    ix=signal.find_peaks(abs(step),height=3,distance=18)[0]
    dt=np.diff(ix)/10
    match=(dt>=4.6)&(dt<=5.6)&(step[ix][1:]*step[ix][:-1]<0)
    longest=run=0
    for ok in match:
        run=run+1 if ok else 0
        longest=max(longest,run)
    return dict(edges=len(ix),max_consecutive_half_cycles=longest)


def main():
    inv=json.loads((OUT/"inventory.json").read_text(encoding="utf-8"))
    e=pd.read_csv(OUT/"ch8_edges.csv",dtype={"tag":str})
    bg=[];ori=[];historical=[];cad=[]
    for r in inv:
        tag=r["tag"]
        with np.load(OUT/"cache"/(tag+".npz")) as z:
            g=r["group"]
            cad.append(dict(batch="battery",case=tag,**cadence(z["dc"])))
            if "背景" in g and "放电" not in g:
                bg.append(dict(batch="battery",case=tag,**measures(*(z[k][20:120] for k in ("dc","rms","bp")))))
            if "背景" not in g:
                length=15 if "20s" in g else 50
                v=z["dc"][20:20+10*length]
                t=(np.arange(len(v))+.5)/10
                edges=e.loc[e.tag.eq(tag),"delta_mv"]
                ori.append(dict(tag=tag,face="side" if g.startswith("侧面") else "front",seconds=length,
                                fund_0p1_mv=1000*abs(fit(v[:,7,None],t,.1)[0]),
                                fund_10p1s_mv=1000*abs(fit(v[:,7,None],t,1/10.1)[0]),
                                down_med_mv=np.median(-edges[edges<0]),up_med_mv=np.median(edges[edges>0])))
    pd.DataFrame(ori).to_csv(OUT/"orientation_equal_duration.csv",index=False)

    tank=Path("D:/Lab/raw/水下信号探测")
    idx=pd.read_csv(BASE/"experiments/202611_tank_e/array_records.csv")
    idx=idx[idx.ni_first.str.contains("1B5105D")].drop_duplicates("filename")
    for f in idx.itertuples():
        if ("水桶正北方-TC2" in f.group and (f.group.endswith("/空白背景") or f.group.endswith("/空桶"))
            or "20261109" in f.group):
            subset="empty" if f.group.endswith("/空桶") else "blank"
            bg.append(dict(batch="tank_"+subset,case=f.filename,**measures(*snapshot(tank/f.path))))
    p=BASE/"experiments/20261112_pump"
    for row in pd.read_csv(p/"inventory.csv").itertuples():
        if row.case.startswith("back"):
            bg.append(dict(batch="pump_powered_stop",case=row.case,**measures(*snapshot(Path(row.source)))))
        with np.load(p/"cache"/row.case/"features.npz") as z:
            v=z["slow_mean"]
        cad.append(dict(batch="pump_1112",case=row.case,**cadence(v)))
        for start in (5,40,70,100):
            if len(v)<(start+10)*10:continue
            x=v[start*10:(start+10)*10]
            historical.append(dict(batch="pump_1112",case=row.case,section=f"{start}-{start+10}s",
                                   **measures(x,None,None)))
    for folder in sorted((BASE/"experiments/20260811_2/exact_archive").glob("*")):
        f=folder/"envelopes.npz"
        if not f.exists():continue
        m=json.loads((folder/"metadata.json").read_text(encoding="utf-8"))
        assert m["channel_names"][7].endswith("1B5105DMod2/ai3")
        case=folder.name.split("__")[0]
        with np.load(f) as z:
            v=z["slow_mean_boxcar"]
        cad.append(dict(batch="cathodic_aug",case=case,**cadence(v)))
        if case.startswith("bkg"):
            bg.append(dict(batch="cathodic_aug_rms_dc_only",case=case,
                           **measures(v[20:120],None,None)))
        s=2 if case.startswith("bkg") else 32
        x=v[s*10:(s+15)*10]
        historical.append(dict(batch="cathodic_aug",case=case,section=f"{s}-{s+15}s",
                               **measures(x,None,None)))
        if case.startswith("cp"):
            historical.append(dict(batch="cathodic_aug_100s",case=case,section="35-135s",
                                   **measures(v[350:1350],None,None)))
    pd.DataFrame(bg).to_csv(OUT/"historical_background_same_units.csv",index=False)
    pd.DataFrame(historical).to_csv(OUT/"historical_ch8_period.csv",index=False)
    pd.DataFrame(cad).to_csv(OUT/"historical_ch8_cadence.csv",index=False)


if __name__=="__main__":
    main()
