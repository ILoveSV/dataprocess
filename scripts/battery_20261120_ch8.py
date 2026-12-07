"""Switch timing and held-duration checks on the atypically biased TC2 channel."""
import json
import numpy as np
import pandas as pd
from scipy import signal,stats
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from battery_20261120_test import OUT,sections,fit


def run():
    inv=json.loads((OUT/"inventory.json").read_text(encoding="utf-8"))
    edges=[];periods=[];windows=[];align=[];fast=[]
    fig,axes=plt.subplots(3,1,figsize=(10,7.6))
    picks={"150341":0,"151237":1,"154256":2}
    for r in inv:
        tag=r["tag"]
        with np.load(OUT/"cache"/(tag+".npz")) as z:
            v=z["dc"]*1000
            ms=z["ms_dc"]
        n=len(v);t=(np.arange(n)+.5)/10
        delta=np.array([v[i:i+3,7].mean()-v[i-3:i,7].mean() for i in range(3,n-2)])
        idx=signal.find_peaks(abs(delta),height=3,distance=18)[0]+3
        sgn=np.sign(delta[idx-3])
        stages=sections(r["group"],r["duration_s"])
        for j,idx0 in enumerate(idx):
            edges.append(dict(tag=tag,time_s=idx0/10,delta_mv=delta[idx0-3]))
        if tag in picks:
            ax=axes[picks[tag]]
            ax.plot(t,v[:,7],lw=1,color="#24578a")
            ax.scatter(idx/10,v[idx,7],s=11,color="#ac3b36")
            if len(stages)==2:ax.axvline(50 if tag=="151237" else 40,ls="--",lw=1,color="gray")
            ax.set(title=["Background","Nominal: background then cycling at 50 s","Nominal: cycling then background at 40 s"][picks[tag]],
                   ylabel="CH8 (mV)",xlim=(0,r["duration_s"]))
        for state,a,b in stages:
            # Omit the uncertain switch between experimental phases, not the individual 5 s edges.
            hit=(idx/10>=a)&(idx/10<b)
            h=idx[hit];s=sgn[hit]
            dt=np.diff(h)/10
            ok=s[1:]!=s[:-1]
            same=(h[2:]-h[:-2])/10
            valid=(s[2:]==s[:-2])&(s[1:-1]!=s[2:])
            periods.append(dict(tag=tag,state=state,edge_count=len(h),half_med_s=np.median(dt[ok]) if ok.any() else None,
                                period_med_s=np.median(same[valid]) if valid.any() else None,
                                step_med_mv=np.median(abs(delta[h-3])) if len(h) else None))
            if state=="active" and len(h):
                diffs=[]
                fastdiffs=[]
                for i,sg in zip(h,s):
                    if i-10<0 or i+10>n:continue
                    diffs.append((v[i+2:i+10].mean(0)-v[i-10:i-2].mean(0))*sg*1000)
                    k=i*100;lo=k-500
                    dx=np.diff(ms[lo:k+501,7])
                    at=lo+1+np.argmax(dx*sg)
                    fastdiffs.append((ms[at+1:at+11].mean(0)-ms[at-11:at-1].mean(0))*sg*1e6)
                if diffs:
                    for j,x in enumerate(np.median(diffs,axis=0)):
                        align.append(dict(tag=tag,ch=j+1,signed_contrast_uv=x))
                    for j,x in enumerate(np.median(fastdiffs,axis=0)):
                        fast.append(dict(tag=tag,ch=j+1,signed_contrast_uv=x))
            for i in range(100,n+1,10):
                if t[i-100]-.05<a-1e-8 or t[i-1]+.05>b+1e-8:continue
                amp=abs(fit(v[i-100:i,7,None],t[i-100:i],.1)[0])
                windows.append(dict(tag=tag,state=state,end_s=i/10,amplitude_mv=amp))
    fig.tight_layout();axes[-1].set_xlabel("Seconds from acquisition start")
    fig.savefig(OUT/"ch8_mixed.png",dpi=150,bbox_inches="tight");plt.close(fig)
    for name,rows in [("ch8_edges",edges),("ch8_timing",periods),("ch8_replay",windows),("edge_locked_channels",align)]:
        pd.DataFrame(rows).to_csv(OUT/(name+".csv"),index=False)
    summary=[]
    for scale,data in [("0.2_1s",align),("1_11ms",fast)]:
        z=pd.DataFrame(data)
        for ch,g in z[z.ch!=8].groupby("ch"):
            x=g.signed_contrast_uv
            summary.append(dict(scale=scale,ch=ch,n=len(x),positive=(x>0).sum(),median_uv=x.median(),
                                p=stats.binomtest((x>0).sum(),len(x)).pvalue))
    f=pd.DataFrame(summary);f["q"]=stats.false_discovery_control(f.p)
    f.to_csv(OUT/"edge_locked_summary.csv",index=False)


if __name__=="__main__":
    run()
