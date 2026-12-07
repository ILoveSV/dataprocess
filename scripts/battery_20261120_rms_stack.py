"""Three-scale event-locked RMS computed from exact 1 ms waveform moments."""
from itertools import product
import json

import numpy as np
import pandas as pd

from battery_20261120_stack import DEST as STACK, PHASE, PRIMARY, plt
from battery_rms_moments import DEST, MOMENTS

SCALES = (10,100,1000)
REL = np.arange(-2200,2201,5)
METRICS = ("plateau","down_edge","up_edge","down_recovery","up_recovery")


def prefix(x):
    return np.vstack((np.zeros(x.shape[1]),np.cumsum(x,axis=0)))


def sliding_rms(mu,var,w):
    """Combine within-block variance and differences between block means."""
    y = mu - mu[:1]
    a,b,c = prefix(y),prefix(y*y),prefix(var)
    avg = (a[w:]-a[:-w])/w
    between = (b[w:]-b[:-w])/w - avg*avg
    within = (c[w:]-c[:-w])/w
    ans = np.full((len(mu)+1,mu.shape[1]),np.nan)
    ans[w//2:len(mu)-w//2+1] = np.sqrt(np.maximum(0,within+between))
    noise = np.full_like(ans,np.nan)
    noise[w//2:len(mu)-w//2+1] = np.sqrt(np.maximum(0,within))
    return ans,noise


def clip_cycles(d):
    return [(round(a*1000),round(b*1000),round(c*1000),sign)
            for a,b,c,sign in d[["start_s","mid_s","end_s","starting_polarity"]].itertuples(index=False,name=None)]


def phase_stack(db,cycles):
    curves=[]
    diff=[]
    for a,b,c,sign in cycles:
        bins = np.rint(np.r_[np.linspace(a,b,51),np.linspace(b,c,51)[1:]]).astype(int)
        x = db[np.rint((bins[:-1]+bins[1:])/2).astype(int)]
        t = (bins[:-1]+bins[1:])/2
        use = ((PHASE>.2)&(PHASE<.4)) | ((PHASE>.6)&(PHASE<.8))
        design = np.column_stack((np.ones(use.sum()), (t[use]-a)/(c-a), PHASE[use]<.5))
        diff.append(-sign*(np.linalg.pinv(design)[2]@x[use]))
        curves.append(np.roll(x-x.mean(0),50 if sign>0 else 0,axis=0))
    return np.mean(curves,axis=0),np.mean(diff,axis=0)


def edge_stack(db,edges,w):
    out,measures = [],[]
    outer = 2200 + w//2
    for sign in (-1,1):
        k = np.array([x for x,s in edges if s==sign and outer<=x<len(db)-outer],dtype=int)
        x = db[k[:,None]+REL]
        base = x[:,(REL>=-2000)&(REL<-1000)].mean(1,keepdims=True)
        y = x-base
        width = max(25,w//2)
        edge = y[:,abs(REL)<=width].mean(1)
        recovery = y[:,(REL>=500)&(REL<1000)].mean(1)-y[:,(REL>=1500)&(REL<2000)].mean(1)
        out.append(y.mean(0))
        measures.append((edge.mean(0),recovery.mean(0)))
    return out,np.stack(measures).reshape(4,db.shape[1])[[0,2,1,3]]


def process():
    c = pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    e = pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    rows = json.loads((DEST/"preflight.json").read_text("utf-8"))
    data = []
    for r in rows:
        tag = r["tag"]
        with np.load(MOMENTS/f"{tag}.npz") as z:
            mu,var = z["mean_v"],z["variance_v2"]
        for w in SCALES:
            a,within = sliding_rms(mu,var,w)
            db = 20*np.log10(np.maximum(a,1e-15))
            for state,cc in c[c.tag==tag].groupby("state"):
                cycles = clip_cycles(cc)
                if state=="active":
                    hits = e[(e.tag==tag)&e.edge_used]
                    edges = [(round(t*1000),s) for t,s in hits[["time_s","polarity"]].itertuples(index=False,name=None)]
                else:
                    edges = [(k,s) for j,k0,_,s0 in cycles for k,s in ((j,s0),(k0,-s0))]
                # Apply the same physical edge exclusions at all scales to keep the cohorts fixed.
                edges = [(k,s) for k,s in edges if 2700<=k<len(db)-2700]
                phase,plateau = phase_stack(db,cycles)
                around,ed = edge_stack(db,edges,w)
                fast_db = 20*np.log10(np.maximum(within,1e-15))
                _,fast_plateau = phase_stack(fast_db,cycles)
                _,fast_edges = edge_stack(fast_db,edges,w)
                fast = np.vstack((fast_plateau,fast_edges))
                metrics = np.vstack((plateau,ed))
                if not all(np.isfinite(x).all() for x in (phase,around,metrics,fast)):
                    raise ValueError(f"Nonfinite stack: {tag}, {state}, {w}")
                data.append(dict(tag=tag,state=state,w=w,cycles=len(cycles),edges=len(edges),
                                 phase=phase,around=around,metrics=metrics,fast=fast))
    return data


def summarize(data):
    files = sorted({r["tag"] for r in data if r["state"]=="active"})
    by = {(r["tag"],r["state"],r["w"]):r for r in data}
    x = np.stack([[by[tag,"active",w]["metrics"] for w in SCALES] for tag in files])
    x = x.reshape(len(files),-1)
    sign = np.array(list(product((-1,1),repeat=len(files))))
    null = sign@x/len(files)
    sd = np.sqrt(np.mean(null**2,axis=0)).clip(1e-14)
    select = np.isin(np.tile(np.arange(12),len(SCALES)*len(METRICS)),PRIMARY)
    maxstat = np.abs(null[:,select]/sd[select]).max(1)
    obs = x.mean(0)/sd
    p = (maxstat[:,None]+1e-12>=abs(obs)).mean(0)
    p[~select] = np.nan
    p = p.reshape(len(SCALES),len(METRICS),12)
    records = []
    details = []
    for wi,w in enumerate(SCALES):
        active = [r for r in data if r["w"]==w and r["state"]=="active"]
        bg = [r for r in data if r["w"]==w and r["state"]=="bg"]
        a,b = [np.stack([r["metrics"] for r in d]) for d in (active,bg)]
        for j,key in enumerate(METRICS):
            for k in range(12):
                records.append(dict(window_ms=w,metric=key,ch=k+1,files=len(active),
                                    response_db=a[:,j,k].mean(),positive_files=(a[:,j,k]>0).sum(),
                                    active_min_db=a[:,j,k].min(),active_max_db=a[:,j,k].max(),
                                    bg_mean_db=b[:,j,k].mean(),bg_max_abs_db=abs(b[:,j,k]).max(),
                                    p_max=p[wi,j,k]))
        for r in active+bg:
            for j,key in enumerate(METRICS):
                for k,v in enumerate(r["metrics"][j]):
                    details.append(dict(tag=r["tag"],state=r["state"],window_ms=w,metric=key,ch=k+1,
                                        cycles=r["cycles"],edges=r["edges"],response_db=v,
                                        within_1ms_db=r["fast"][j,k]))
    return pd.DataFrame(records),pd.DataFrame(details)


def plot(data,mode,width):
    fig,axes = plt.subplots(4,3,figsize=(12,9),layout="constrained")
    group = {state:[r for r in data if r["w"]==width and r["state"]==state] for state in ("active","bg")}
    for ax,j in zip(axes.flat,range(12)):
        ax.axhline(0,color=".75",lw=.7)
        if mode=="cycle":
            for state,col,label in [("active","#217991","循环"),("bg","#888888","背景伪周期")]:
                y=np.mean([r["phase"][:,j] for r in group[state]],axis=0)
                ax.plot(PHASE*10,y,color=col,label=label,lw=1.15)
            ax.axvline(5,color=".65",ls=":",lw=.7)
        else:
            for i,col,label in [(0,"#217991","CH8 下跳"),(1,"#bb6532","CH8 上跳")]:
                for state in ("active","bg"):
                    y=np.mean([r["around"][i][:,j] for r in group[state]],axis=0)
                    ax.plot(REL/1000,y,color=col if state=="active" else ".65",lw=1,
                            ls="-" if state=="active" else "--",label=label if state=="active" else "背景伪触发" if i==0 else None)
            ax.axvline(0,color=".65",ls=":",lw=.7)
        ax.set_title(f"CH{j+1}"+("（触发参考）" if j==7 else "（高噪声，单列）" if j==10 else ""))
        ax.set_ylabel("RMS 相对变化 (dB)")
    axes[0,0].legend(loc="best",fontsize=8)
    fig.suptitle(f"{width} ms 滑窗去均值 RMS · "+("整周期叠加" if mode=="cycle" else "通断边沿叠加"))
    fig.supxlabel("归一化周期：0 和 5 为 CH8 下跳、上跳" if mode=="cycle" else "距 CH8 边沿的时间 (s)")
    fig.savefig(DEST/f"{mode}_{width}ms.png",dpi=135)
    plt.close(fig)


def main():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    data=process()
    summary,details=summarize(data)
    summary.to_csv(DEST/"summary.csv",index=False,float_format="%.8g")
    details.to_csv(DEST/"per_record.csv",index=False,float_format="%.8g")
    for w in SCALES:
        for mode in ("cycle","edge"):
            plot(data,mode,w)


if __name__=="__main__":
    main()
