"""Compare deep sea-calibration dips against the tank's fast recovery ramp."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

from resolve_response_dynamics import ROOT, FS, channels, segment, tank

OUT = ROOT/"analysis/output_model_validation_20261201"


def main():
    inv=pd.read_csv(ROOT/"analysis/sea_angle_20261130/inventory_qc.csv")
    group=inv[inv.device.eq("TC1") & inv.beta.eq(90) & inv.distance.eq(1.6) & ~inv.blank]
    t=np.arange(25)*1e6/FS
    rows, examples=[],[]
    for r in group.itertuples():
        p,=Path("D:/Lab/raw").rglob(r.tag+".tdms")
        with channels(p) as ch:
            base=np.median(segment(ch[11],1,2.8))
            y=base-segment(ch[11],5.5,7.7)
        ends=np.flatnonzero(np.diff(np.r_[False,y>.5,False]))
        for a,b in zip(ends[::2],ends[1::2]):
            if b==len(y) or b-a<10:
                continue
            k=a+np.argmax(y[a:b])
            if k+len(t)>len(y) or y[k]<2:
                continue
            x=y[k:k+len(t)]/y[k]
            def loss(T):
                return np.mean((x-np.maximum(1-t/T,0))**2)
            grid=np.geomspace(3,5000,82)
            j=np.argmin([loss(T) for T in grid])
            est=minimize_scalar(loss,bounds=(grid[max(j-1,0)], grid[min(j+1,len(grid)-1)]),
                                method="bounded")
            settled=all(y[b:min(b+8,len(y))]<.5)
            v=y[k:b+1]/y[k]
            tv=np.arange(len(v))*1e6/FS
            pred=np.maximum(1-tv/est.x,0)
            later=tv>60
            tail_err=np.sqrt(np.mean((v[later]-pred[later])**2)) if later.any() else np.nan
            rows.append(dict(file=r.tag,t_s=5.5+k/FS,peak_v=y[k],width_us=(b-a)/FS*1e6,
                             trough_to_exit_us=(b-k)/FS*1e6,quiet_20us=settled,
                             ramp30_rmse=np.sqrt(loss(30)),free_ramp_rmse=np.sqrt(est.fun),
                             fit_us=est.x,tail_rmse=tail_err))
            examples.append(v[:161])
    d=pd.DataFrame(rows)
    d.to_csv(OUT/"sea_vs_tank_ramps.csv",index=False,encoding="utf-8-sig")
    e,_,ix,w=tank()
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(1,3,figsize=(12,3.55),sharey=True,layout="constrained")
    for y in w[e.ch.eq(2)]:
        ax[0].plot(ix/FS*1e6,y,alpha=.6,color="#24668c")
    ax[0].set(title="水塔 CH2 · 8 次主事件",xlim=(0,330),ylabel="下探幅度 / 峰值")
    q=d[d.trough_to_exit_us.between(90,300)].sort_values("free_ramp_rmse")
    for a,(i,label) in zip(ax[1:],[(q.index[len(q)//10],"海试 CH12 · 初段较接近斜坡"),
                                 (q.index[len(q)//2],"海试 CH12 · 典型误差样例")]):
        u=np.arange(len(examples[i]))*1e6/FS
        tt=np.arange(133)*1e6/FS
        a.plot(u,examples[i],"o-",ms=2,color="#24668c",label="海试实测")
        a.plot(tt,np.maximum(1-tt/30,0),"--",color="#b25d39",label="水塔 30 µs 斜坡")
        a.plot(tt,np.maximum(1-tt/d.loc[i,"fit_us"],0),color="#148272",label="首 60 µs 拟合")
        a.axvspan(0,60,color=".5",alpha=.10)
        a.set(title=label,xlim=(0,330))
        a.legend(fontsize=7)
    for a in ax:
        a.set_xlabel("自下探峰附近起算 (µs)")
        a.grid(alpha=.16)
    fig.savefig(OUT/"sea_vs_tank_ramps.png",dpi=165)
    cols=["peak_v","width_us","trough_to_exit_us","ramp30_rmse","free_ramp_rmse","fit_us","tail_rmse"]
    print("counts:",len(d),d.quiet_20us.sum())
    print(d.groupby("file")[cols].median().round(3).to_string())
    print(d[cols].quantile([.1,.5,.9]).round(3).to_string())


if __name__=="__main__":
    main()
