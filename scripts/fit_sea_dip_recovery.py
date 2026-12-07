"""Fit early sea-dip recovery and test prediction on its later samples."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from resolve_response_dynamics import FS, ROOT, channels, segment

OUT = ROOT/"analysis/output_model_validation_20261201"


def shape(t,p):
    T,gamma=p[:2]
    slow=np.maximum(1-t/T,0)**gamma
    if len(p)==2:
        return slow
    a,b,f,tau=p[2:]
    phase=2*np.pi*f*t/1000
    return slow+np.exp(-t/tau)*(a*np.sin(phase)+b*(np.cos(phase)-slow))


def fit(t,y,kind):
    if kind=="ramp":
        r=least_squares(lambda p:shape(t,[p[0],1])-y,[t[-1]*1.7],bounds=([10],[3000]))
        return np.r_[r.x,1]
    extra=kind=="ripple"
    guesses=(32,42,52) if extra else (0,)
    best=None
    for f in guesses:
        seed=[t[-1]*1.7,1]+([.04,0,f,170] if extra else [])
        lo=[10,.35]+([-.6,-.6,15,12] if extra else [])
        hi=[3000,4]+([.6,.6,90,3000] if extra else [])
        r=least_squares(lambda p:shape(t,p)-y,seed,bounds=(lo,hi),max_nfev=300)
        if best is None or r.cost<best.cost:
            best=r
    return best.x


def main():
    d=pd.read_csv(OUT/"sea_vs_tank_ramps.csv")
    eligible=d[d.trough_to_exit_us.between(140,500)].copy()
    rows,cases=[],[]
    for file,g in eligible.groupby("file"):
        p,=Path("D:/Lab/raw").rglob(file+".tdms")
        # Cover the width range deterministically; do not select by fit quality.
        speed=g.sort_values(["trough_to_exit_us","t_s"])
        take=speed.iloc[np.linspace(0,len(speed)-1,24).astype(int)]
        with channels(p) as ch:
            baseline=np.median(segment(ch[11],1,2.8))
            for r in take.itertuples():
                k=round(r.t_s*FS)
                n=round(r.trough_to_exit_us*FS/1e6)+1
                y=(baseline-ch[11][k:k+n])/r.peak_v
                u=np.arange(n)/FS*1e6
                last=int(n*.60)
                row=dict(file=file,t_s=r.t_s,width_us=r.trough_to_exit_us,depth_v=r.peak_v)
                preds={}
                for kind in ("ramp","curved","ripple"):
                    p0=fit(u[:last],y[:last],kind)
                    pred=shape(u,p0)
                    row[kind+"_holdout"]=np.sqrt(np.mean((pred[last:]-y[last:])**2))
                    preds[kind]=pred
                    if kind=="ripple":
                        full=fit(u,y,kind)
                        row["freq_train_khz"]=p0[4]
                        row["freq_full_khz"]=full[4]
                        row["full_rmse"]=np.sqrt(np.mean((shape(u,full)-y)**2))
                        row["ramp_time_full_us"]=full[0]
                        row["curvature_full"]=full[1]
                        row["ripple_tau_full_us"]=full[5]
                        preds["full"]=shape(u,full)
                rows.append(row)
                cases.append((u,y,last,preds))
    out=pd.DataFrame(rows)
    out.to_csv(OUT/"sea_dip_recovery_fits.csv",index=False,encoding="utf-8-sig")
    cols=["ramp_holdout","curved_holdout","ripple_holdout","full_rmse","freq_train_khz","freq_full_khz"]
    print("eligible",len(eligible),"sampled",len(out))
    print(out.groupby("file")[cols].median().round(3).to_string())
    print(out[cols].quantile([.1,.5,.9]).round(3).to_string())
    print("improves over ramp:",(out.ripple_holdout<out.ramp_holdout).sum())
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axs=plt.subplots(2,3,figsize=(12.4,6.8),layout="constrained",sharey=True)
    selected=out.sort_values("ripple_holdout").iloc[[12,36,59,60,83,107]]
    for ax,(i,r) in zip(axs.flat,selected.iterrows()):
        u,y,last,pred=cases[i]
        ax.axvspan(0,u[last-1],color="#dce9ee",alpha=.7)
        ax.plot(u,y,".",color="#262626",ms=3,label="实测采样点")
        ax.plot(u,pred["ramp"],"--",color="#ac693f",lw=1,label="单斜坡预测")
        ax.plot(u,pred["ripple"],color="#187061",lw=1.5,label="回升＋起伏预测")
        ax.plot(u,pred["full"],":",color="#62499a",lw=1.2,label="全段拟合")
        ax.set_title(f"{r.t_s:.3f} s · 深度 {r.depth_v:.1f} V",loc="left")
        ax.grid(alpha=.15)
    axs[0,0].legend(fontsize=7)
    for ax in axs[-1]:
        ax.set_xlabel("距最低点时间 (µs)")
    for ax in axs[:,0]:
        ax.set_ylabel("下探幅度 / 深度")
    fig.suptitle("海试 TC1 CH12 · 蓝灰区拟合，右侧检验回升预测")
    fig.savefig(OUT/"sea_dip_recovery_fits.png",dpi=165)


if __name__=="__main__":
    main()
