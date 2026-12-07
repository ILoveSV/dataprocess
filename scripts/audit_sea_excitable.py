"""Test event scaling, recovery memory, and pre-event structure on CH12."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.ndimage import maximum_filter1d
from scipy.signal import find_peaks
from scipy.stats import spearmanr

from scan_nonlinear_transition import OUT, FS, matched, channels, runs, segment
from check_weak_sea_template import residual
from resolve_response_dynamics import spectrum_frequency


def weak():
    rows, shapes = [], []
    pad=np.arange(-40,121)
    for series,v,p in matched():
        if not series.startswith("11.25"):
            continue
        with channels(p) as ch:
            c=ch[11]
            f=spectrum_frequency(segment(c,1,1.3))
            train=residual(c,1,2,f).ravel()
            lim=np.quantile(-train,.9999)
            for state,start,end in [("pre",2,2.8),("mid",5.5,7.7),("post",10.5,12.3)]:
                y=residual(c,start,end,f)
                for j,x in enumerate(y):
                    hits=find_peaks(-x,height=lim,distance=200)[0]
                    for k in hits:
                        if k<40 or k+121>=len(x):
                            continue
                        above=np.flatnonzero(-x[k:k+121]<.25*(-x[k]))
                        width=float(above[0]/FS*1e6) if len(above) else np.nan
                        rows.append(dict(file=p.stem,voltage=v,state=state,depth=-x[k],width_us=width,
                                         time_s=start+j*.1+k/FS,cutoff=lim,align="minimum"))
                        shapes.append(x[k+pad])
    return pd.DataFrame(rows),pad,np.asarray(shapes)


def strong():
    d=pd.read_csv(OUT/"shared_42k_line_projection.csv")
    d=d[d.file.ne("battery")&d.ch.eq(12)&d.selection.eq("outside")]
    rows, states, shapes=[],[],[]
    pad=np.arange(-160,241)
    for r in d.itertuples():
        p,=Path("D:/Lab/raw").rglob(r.file+".tdms")
        with channels(p) as ch:
            c=ch[11]
            base=np.median(segment(c,1,2.8))
            y=segment(c,5.5,7.7)-base
        dpos=-y
        mask=maximum_filter1d(dpos>.5,size=81)
        ts=np.arange(len(y))/FS
        carrier=np.exp(-2j*np.pi*r.peak_hz*ts)
        for gap in (0,500,1000,2000):
            events=runs(dpos,.5,gap)
            prev=None
            for a,b in events:
                if a<160 or b>=len(y) or a+241>=len(y):
                    continue
                k=a+np.argmax(dpos[a:b])
                depth=dpos[k]
                # Relative recovery metric, not the threshold used to find the event.
                ret=np.flatnonzero(dpos[k:b+1]<=.25*depth)
                width=ret[0]/FS*1e6 if len(ret) else np.nan
                rows.append(dict(file=r.file,gap_us=gap,depth=depth,width_us=width,
                                 period_ms=(a-prev[0])/FS*1000 if prev else np.nan,
                                 quiet_ms=(a-prev[1])/FS*1000 if prev else np.nan,
                                 prev_depth=prev[2] if prev else np.nan,
                                 onset_s=5.5+a/FS))
                if gap==500:
                    shapes.append((r.file,a,depth,y[a+pad]))
                    # For the risk-set comparison, both times must follow a quiet 4 ms.
                    for label,j in [("event",a),("control",a-400)]:
                        hi=j-100
                        lo=hi-1600
                        if lo<0 or mask[lo:hi].any():
                            continue
                        x=y[lo:hi]
                        w=np.hanning(len(x))
                        q=2*(x-np.sum(x*w)/w.sum())*w*carrier[lo:hi]/w.sum()
                        z=np.sum(q)
                        neighbor=np.median([abs(np.sum(q*np.exp(-2j*np.pi*off*ts[lo:hi])))
                                            for off in (-750,-500,500,750)])
                        states.append(dict(file=r.file,anchor=a,kind=label,line_uv=abs(z)*1e6,
                                           neighbor_uv=neighbor*1e6,level_mv=np.median(x)*1000))
                prev=(a,b,depth)
    return pd.DataFrame(rows),pad,shapes,pd.DataFrame(states)


def main():
    w,wt,wy=weak()
    s,st,sy,p=strong()
    w.to_csv(OUT/"excitable_weak_events.csv",index=False,encoding="utf-8-sig")
    s.to_csv(OUT/"excitable_strong_events.csv",index=False,encoding="utf-8-sig")
    p.to_csv(OUT/"excitable_own_line_before.csv",index=False,encoding="utf-8-sig")
    print("weak counts and medians")
    print(w.groupby(["voltage","state"])[["depth","width_us"]].agg(["count","median","max"]).round(4).to_string())
    print("strong rank correlations, by file")
    for (gap,file),g in s.groupby(["gap_us","file"]):
        rho=lambda x,y:spearmanr(g[x],g[y],nan_policy="omit").statistic
        print(gap,file,len(g),round(rho("depth","width_us"),3),round(rho("quiet_ms","depth"),3),
              round(rho("period_ms","depth"),3))
    if len(p):
        print(p.groupby(["file","kind"])[["line_uv","level_mv"]].agg(["size","median"]).round(3))
        a=p.pivot(index=["file","anchor"],columns="kind",values=["line_uv","level_mv"]).dropna()
        print("matched own line",len(a), (a.xs("event",axis=1,level=1)-a.xs("control",axis=1,level=1)).median())
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    a=s[s.gap_us.eq(500)]
    fig,ax=plt.subplots(1,2,figsize=(11.8,4.4),layout="constrained")
    for v,col in [(8,"#527b9a"),(16,"#209278")]:
        q=w[w.voltage.eq(v)&w.state.eq("mid")]
        ax[0].scatter(q.depth*1e3,q.width_us,s=8,alpha=.22,color=col,label=f"11.25 {v} V 残差")
    ax[0].scatter(a.depth*1e3,a.width_us,s=9,alpha=.28,color="#ad5934",label="11.30 16 V 强下探")
    ax[0].set(xscale="log",yscale="log",xlabel="峰值偏移 (mV)",ylabel="回落到峰值 25% 的用时 (µs)",
              title="幅值与恢复时间")
    for k,(name,q) in enumerate(a.groupby("file")):
        ax[1].scatter(q.quiet_ms,q.depth,s=8,alpha=.32,label=f"记录 {k+1}")
    ax[1].set(xscale="log",xlabel="上一簇越限结束至下一簇开始 (ms)",ylabel="下一簇深度 (V)",
              title="安静间隔与下一簇深度")
    for aa in ax:
        aa.legend(fontsize=8)
        aa.grid(alpha=.15)
    fig.savefig(OUT/"excitable_depth_recovery_interval.png",dpi=160)
    fig,ax=plt.subplots(1,2,figsize=(11.8,4.25),layout="constrained")
    for state,label,col in [("pre","16 V 前段","#597287"),("mid","16 V 中段","#a65e36"),
                             ("post","16 V 后段","#28856c")]:
        keep=w.voltage.eq(16)&w.state.eq(state)
        z=wy[keep]*1e3
        if len(z):
            ax[0].plot(wt*1e6/FS,np.median(z,axis=0),color=col,label=f"{label} · {len(z)}")
    ax[0].set(title="毫伏级残差 · 按局部最低点对齐",ylabel="去周期残差 (mV)")
    z=np.asarray([x[-1] for x in sy])
    d=np.asarray([x[2] for x in sy])
    for j,keep in enumerate([d<=np.quantile(d,.33),d>=np.quantile(d,.67)]):
        ax[1].plot(st*1e6/FS,np.median(z[keep],axis=0),label=("较浅" if j==0 else "较深"),lw=1.5)
    ax[1].set(title="伏级强下探 · 按首次越限对齐",ylabel="相对前段原始电压 (V)")
    for aa in ax:
        aa.axvline(0,color=".5",ls="--",lw=.7)
        aa.set_xlabel("距对齐点的时间 (µs)")
        aa.grid(alpha=.15)
        aa.legend(fontsize=8)
    fig.savefig(OUT/"excitable_event_alignment.png",dpi=160)


if __name__=="__main__":
    main()
