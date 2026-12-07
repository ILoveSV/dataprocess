"""Leave-one-record-out identification of the slow CH12 recovery dynamics."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.ndimage import uniform_filter1d
from scipy.optimize import least_squares
from scipy.stats import spearmanr

from resolve_response_dynamics import FS, channels, segment
from fit_sea_dip_recovery import OUT

DT=1e6/FS


def collect():
    d=pd.read_csv(OUT/"sea_vs_tank_ramps.csv")
    d=d[d.trough_to_exit_us.between(70,620)&d.peak_v.gt(2)]
    rows=[]
    for file,g in d.groupby("file"):
        path,=Path("D:/Lab/raw").rglob(file+".tdms")
        g=g.sort_values(["peak_v","t_s"])
        g=g.iloc[np.linspace(0,len(g)-1,min(len(g),160)).astype(int)]
        with channels(path) as ch:
            base=np.median(segment(ch[11],1,2.8))
            x=base-segment(ch[11],5.5,7.7)
        for r in g.itertuples():
            i=round((r.t_s-5.5)*FS)
            n=round(r.trough_to_exit_us/DT)+1
            y=x[i:i+n]
            if len(y)!=n:
                continue
            rows.append((file,r.t_s,r.peak_v,y))
    return rows


def samples(events, width, separate=False):
    meta, data, gates=[],[],[]
    half=width//2
    for i,(file,time,peak,y) in enumerate(events):
        if separate:
            tt=np.arange(-half,half+1)*DT
            q=2*np.pi*.04307*tt
            D=np.column_stack((np.ones(width),tt,(tt/tt[-1])**2,np.cos(q),np.sin(q)))
            weights=np.linalg.pinv(D)[0]
            trend=np.convolve(np.pad(y,half,mode="edge"),weights[::-1],mode="valid")
        else:
            trend=uniform_filter1d(y,size=width,mode="nearest")
        # Discard the filter edges and initialize from the first clean trend sample.
        j=half+2
        stop=len(y)-half
        if stop-j<10:
            continue
        a=trend[j]
        if a<1:
            continue
        t=np.arange(stop-j)*DT
        u=trend[j:stop]
        meta.append(dict(id=i,file=file,time_s=time,peak_v=peak,initial_v=a,n=len(t)))
        data.append((i,t,u,y[j:stop]))
        for target in (1.0,1.5,2.0,2.5,3.0,3.5,4.0,4.5,5.0):
            k=np.flatnonzero((u[:-1]>target)&(u[1:]<=target))
            if len(k) and 4<=k[0]<len(u)-5 and a>target+.35:
                ii=k[0]+np.arange(-4,5)
                slope=-np.polyfit(t[ii],u[ii],1)[0]
                gates.append(dict(id=i,file=file,depth=a,x_v=target,speed=slope*1000))
    return pd.DataFrame(meta).set_index("id"),data,pd.DataFrame(gates)


def forward(t,a,p,kind):
    # dx/dt = -k (A/4)^beta (x/1V)^exponent, with x=0 absorbing.
    k=np.exp(p[0])
    expo={"ramp":0,"exp":1}.get(kind,p[1] if len(p)>1 else 0)
    beta=p[2] if kind=="depth" else 0
    kp=k*(a/4)**beta
    if abs(expo-1)<1e-6:
        return a*np.exp(-kp*t)
    q=1-expo
    z=a**q-q*kp*t
    return np.maximum(z,1e-12)**(1/q) if q>0 else z**(1/q)


def leave_out(meta,data):
    info=dict((i,(t,x,raw)) for i,t,x,raw in data)
    rows,models,predictions=[],[],{}
    for file,held in meta.groupby("file"):
        ids=meta.index[meta.file.ne(file)]
        vec=[(meta.loc[i,"initial_v"],*info[i][:2]) for i in ids]
        for kind in ("ramp","exp","power","depth"):
            n={"ramp":1,"exp":1,"power":2,"depth":3}[kind]
            def err(p):
                return np.concatenate([(forward(t,a,p,kind)-x)/(a*np.sqrt(len(x))) for a,t,x in vec])
            sol=least_squares(err,[-3.6,0,-.4][:n],
                              bounds=([-8,-2,-3][:n],[-1,2,3][:n]),loss="linear")
            models.append(dict(file=file,kind=kind,k=np.exp(sol.x[0]),
                               exponent=sol.x[1] if n>1 else int(kind=="exp"),
                               beta=sol.x[2] if n==3 else 0))
            for i,r in held.iterrows():
                t,x,raw=info[i]
                y=forward(t,r.initial_v,sol.x,kind)
                # A fixed ripple frequency, with coefficients fitted only on the first 50 us.
                basis=np.column_stack((np.sin(2*np.pi*.04307*t),np.cos(2*np.pi*.04307*t)))
                early=t<=50
                late=t>50
                raw_after=np.nan
                ripple=np.zeros(len(t))
                if late.sum()>=8:
                    coef=np.linalg.lstsq(basis[early],(raw-y)[early],rcond=None)[0]
                    ripple=basis@coef
                    raw_after=np.sqrt(np.mean((raw[late]-y[late]-ripple[late])**2))/r.peak_v
                rows.append(dict(id=i,file=file,kind=kind,peak_v=r.peak_v,
                                 trend_rmse=np.sqrt(np.mean((y-x)**2))/r.peak_v,raw_late_rmse=raw_after))
                predictions[(i,kind)]=(t,raw,x,y,y+ripple)
    return pd.DataFrame(rows),pd.DataFrame(models),predictions


def main():
    events=collect()
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    for width in (9,19,17,25):
        meta,data,g=samples(events,width,separate=width in (17,25))
        scores,m,p=leave_out(meta,data)
        for name,tab in [("scores",scores),("parameters",m),("gates",g)]:
            tab.to_csv(OUT/f"recovery_dynamics_{name}_{width}.csv",index=False,encoding="utf-8-sig")
        g["initial_depth"]=pd.cut(g.depth,[0,3,5,7,20],labels=["<3 V","3–5 V","5–7 V",">7 V"])
        print("width",width,"events",len(meta))
        print(scores.groupby("kind")[["trend_rmse","raw_late_rmse"]].median().round(3))
        print(scores.groupby(["file","kind"]).trend_rmse.median().unstack().round(3))
        print(g.groupby(["x_v","initial_depth"],observed=True).speed.agg(["median","size"]).round(1).loc[[1.5,2.0,2.5,3.0]].to_string())
        print(m.groupby("kind")[["k","exponent","beta"]].median().round(3))
        if width!=17:
            continue
        fig,axs=plt.subplots(1,3,figsize=(13.5,4.2),layout="constrained")
        for name,q in g.groupby("initial_depth",observed=True):
            qq=q.groupby("x_v").speed.agg(["median","size"]).query("size>=12")
            axs[0].plot(qq.index,qq["median"],".-",label=name)
        axs[0].set(xlabel="当前下探深度 x (V)",ylabel="局部回升速度 (mV/µs)",title="同一电压处比较回升速度")
        axs[0].legend(fontsize=8,title="初始深度")
        check=scores[scores.kind.eq("depth")&scores.peak_v.between(5,8)&scores.raw_late_rmse.notna()].sort_values("trend_rmse")
        i=check.iloc[len(check)//2].id
        t,raw,x,y,yr=p[(i,"depth")]
        axs[1].plot(t,raw,".",ms=2.7,color="#404040",label="留出原始点")
        axs[1].plot(t,x,color="#888",lw=1,label="平滑回升参考")
        axs[1].plot(t,p[(i,"power")][3],"--",color="#b35f35",label="只依赖当前深度")
        axs[1].plot(t,yr,color="#168071",lw=1.4,label="加入初始深度和起伏")
        axs[1].axvspan(0,50,color=".6",alpha=.12)
        axs[1].set(xlabel="从回升初值起算 (µs)",ylabel="下探深度 (V)",title="留出一次记录中的例子")
        axs[1].legend(fontsize=7)
        med=scores.groupby(["file","kind"]).trend_rmse.median().unstack()
        order=["exp","ramp","power","depth"]
        for _,h in med.iterrows():
            axs[2].plot(range(4),100*h[order],".-",alpha=.55)
        axs[2].set(xticks=range(4),xticklabels=["指数","恒速","F(x)","F(x,A)"],
                   ylabel="回升留出误差 (%峰值)",title="五条整记录留出")
        for ax in axs:
            ax.grid(alpha=.15)
        fig.savefig(OUT/"recovery_dynamics_validation.png",dpi=165)
    r=pd.read_csv(OUT/"sea_dip_recovery_fits.csv")
    for n in ("freq_full_khz","ripple_tau_full_us"):
        print(n,"rank by depth",spearmanr(r.depth_v,r[n]).statistic,
              "medians by record",r.groupby("file")[n].median().round(2).tolist())
    print("tau at upper bound",sum(r.ripple_tau_full_us>=2998),len(r))


if __name__=="__main__":
    main()
