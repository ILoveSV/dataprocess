"""Stream TC2 battery calibration records; preserve subsecond and multiband features."""
from pathlib import Path
import json
import numpy as np
from scipy import fft
from nptdms import TdmsFile
from analyze_202611_tank_e import array_features

ROOT=Path("D:/Lab/raw/TC2-电池电源标定")
OUT=Path(__file__).resolve().parents[1]/"analysis/battery_20261120"
BANDS=[(10,100),(100,1000),(1000,20000),(20000,80000),(80000,199900),(3990,4020),(7990,8020),(11990,12020)]
FS=400000


def extract(p):
    dv,sd,mu,pk,n,stamp,ni=array_features(p)
    assert "1B5105D" in ni
    m=len(mu)//100
    base=np.median(mu[:1000],axis=0)
    rms=np.median(sd[:1000],axis=0)
    good=(abs(base-np.median(base))<.5)&(rms>1e-8)&(rms<4*np.median(rms))
    assert good.sum()>=3
    ref=np.maximum(np.quantile(dv[:1000],.99,axis=0),1e-12)
    z=dv/ref
    score=np.partition(z[:,good],-3,axis=1)[:,-3]
    def cube(x):
        return x[:m*100].reshape(m,100,12)
    arrays=dict(dc=cube(mu).mean(1), rms=np.sqrt((cube(sd)**2).mean(1)), excitation=cube(dv).max(1),
                slow=cube(mu).std(1),peak=cube(pk).max(1),q99=ref,bias=base,r0=rms,good=good,
                # 1 ms metrics kept for checking weak repeated edges and timing, not raw waveform copies.
                pulse=score.astype("f4"), ms_dc=(mu-base).astype("f4"))
    w=np.hanning(40001)[:-1]
    power=[]
    carry=np.empty((12,0))
    with TdmsFile.open(p) as f:
        g,=f.groups()
        assert all(c.properties["unit_string"]=="Volts" for c in g.channels())
        for ch in f.data_chunks():
            a=np.concatenate([carry,np.stack([c[:] for c in ch[g.name].channels()])],axis=1)
            blocks=a.shape[1]//40000
            carry=a[:,blocks*40000:].copy()
            if blocks:
                b=a[:,:blocks*40000].reshape(12,blocks,40000)
                ps=abs(fft.rfft((b-b.mean(-1,keepdims=True))*w,axis=-1,workers=3))**2
                power.append(np.stack([ps[:,:,lo//10:hi//10].sum(-1).T for lo,hi in BANDS],axis=-1))
    arrays["bp"]=np.concatenate(power)
    assert len(arrays["bp"])==m
    tag=p.name[8:14]
    np.savez(OUT/"cache"/(tag+".npz"),**arrays)
    return dict(tag=tag,source=str(p),group=p.parent.name,duration_s=n/FS,stamp=stamp,
                good=";".join(map(str,1+np.flatnonzero(good))),max_pulse=float(score[1000:].max()))


if __name__=="__main__":
    (OUT/"cache").mkdir(parents=True,exist_ok=True)
    rows=[]
    for p in sorted(ROOT.rglob("*.tdms"),key=lambda f:f.name):
        r=extract(p)
        print(r["tag"],r["group"],r["good"],r["max_pulse"],flush=True)
        rows.append(r)
    (OUT/"inventory.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
