"""Conditional forced/free shared damping profile, with whole-record holdout."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.signal import fftconvolve

from resolve_response_dynamics import FS, channels, segment
from fit_narrowline_envelope import OUT

TAU=np.array([.25,.5,1,2,4,7,10,14,20,24,40,80,160,400,np.inf])
FREQ=np.arange(42.0,44.01,.125)
SHIFTS=np.arange(-.18,.181,.002)


def weak_loss():
    d=pd.read_csv(OUT/"battery_envelope.csv")
    d=d[(abs(d.t_s)<.42)]
    records=sorted(d.file.unique())
    dt=.002
    weak={}
    for window,g in d.groupby("window_ms"):
        stack=[]
        for kind,dd in g.groupby("direction"):
            mat=dd.groupby(["file","t_s"]).norm.median().unstack(0)[records]
            t=mat.index.to_numpy()
            # At the carrier, the free response rotates at the pole detuning.
            tt=np.arange(-.8,.801,dt)
            fine=.0001
            fine_t=np.arange(-1.05,1.051,fine)
            w=np.hanning(round(window/1000/fine)+1)
            w/=w.sum()
            read=np.rint((t[None,:]-SHIFTS[:,None]-fine_t[0])/fine).astype(int)
            a=mat.to_numpy().T
            losses=np.empty((len(TAU),len(FREQ),len(SHIFTS),len(a)))
            for i,tau in enumerate(TAU):
                for j,f in enumerate(FREQ):
                    q=np.exp((-1000/tau+2j*np.pi*(f-42.23)*1000)*np.maximum(fine_t,0))
                    z=np.where(fine_t<0,0,1-q) if kind=="on" else np.where(fine_t<0,1,q)
                    pred=abs(fftconvolve(z,w,mode="same")[read])
                    if kind=="off":
                        pred=1-pred
                    losses[i,j]=((pred[:,None,:]-a[None,:,:])**2).mean(axis=-1)
            stack.append(losses)
        weak[window]=stack
    return records,weak


def strong_loss():
    d=pd.read_csv(OUT/"sea_dip_recovery_fits.csv")
    losses={}
    samples={}
    for file,g in d.groupby("file"):
        p,=Path("D:/Lab/raw").rglob(file+".tdms")
        rows=[]
        with channels(p) as ch:
            base=np.median(segment(ch[11],1,2.8))
            for r in g.itertuples():
                k=round(r.t_s*FS)
                n=round(r.width_us*FS/1e6)+1
                y=(base-ch[11][k:k+n])/r.depth_v
                t=np.arange(len(y))/FS*1000
                j=int(n*.6)
                a=[]
                for tau in TAU:
                    decay=np.exp(-t/tau)
                    q=[]
                    for f in FREQ:
                        phase=2*np.pi*f*t
                        # Independent event initial quadratures and local slow trend.
                        w=np.column_stack((np.ones(len(t)),t,decay*np.cos(phase),decay*np.sin(phase)))
                        fit=np.linalg.lstsq(w[:j],y[:j],rcond=None)[0]
                        q.append(np.mean((w[j:]@fit-y[j:])**2))
                    a.append(q)
                rows.append(a)
                samples[(file,r.t_s)]=(t,y,j)
        losses[file]=np.asarray(rows)
    return losses,samples


def weak_profile(stack,train,test):
    out=[]
    for loss in stack:
        shift=np.argmin(np.median(loss[:,:,:,train],axis=-1),axis=2)
        vals=loss[np.arange(len(TAU))[:,None],np.arange(len(FREQ))[None,:],shift]
        out.append((np.median(vals[:,:,train],axis=-1),np.median(vals[:,:,test],axis=-1)))
    return np.mean(out,axis=0)


def main():
    files,W=weak_loss()
    S,_=strong_loss()
    results,profile=[],[]
    n=len(S)
    for window,stack in W.items():
        for j,file in enumerate(S):
            we=np.arange(len(files))%n==j
            lwt,lwe=weak_profile(stack,~we,we)
            st=np.median(np.concatenate([v for k,v in S.items() if k!=file]),axis=0)
            se=np.median(S[file],axis=0)
            kw=np.unravel_index(np.argmin(lwt),lwt.shape)
            ks=np.unravel_index(np.argmin(st),st.shape)
            # Balance tasks by their training error under the independent models.
            z=.5*(lwt/lwt[kw]+st/st[ks])
            k=np.unravel_index(np.argmin(z),z.shape)
            for i,tau in enumerate(TAU):
                profile.append(dict(window=window,fold=j,tau_ms=tau,weak=lwt[i].min()/lwt[kw],
                                    strong=st[i].min()/st[ks],joint=z[i].min()))
            for name,a,b in [("shared",k,k),("independent",kw,ks)]:
                results.append(dict(window=window,fold=j,model=name,weak_tau=TAU[a[0]],strong_tau=TAU[b[0]],
                                    weak_damped_khz=FREQ[a[1]],damped_khz=FREQ[b[1]],weak_rmse=np.sqrt(lwe[a]),
                                    strong_rmse=np.sqrt(se[b])))
    a=pd.DataFrame(results)
    p=pd.DataFrame(profile)
    a.to_csv(OUT/"shared_oscillator_holdout.csv",index=False,encoding="utf-8-sig")
    p.to_csv(OUT/"shared_oscillator_profile.csv",index=False,encoding="utf-8-sig")
    print(a.groupby(["window","model"])[["weak_tau","strong_tau","damped_khz","weak_rmse","strong_rmse"]].median().round(4).to_string())
    print(a[["window","fold","model","weak_tau","strong_tau","damped_khz"]].to_string(index=False))
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axes=plt.subplots(1,3,figsize=(12.8,3.8),layout="constrained",sharey=True)
    for ax,(w,g) in zip(axes,p.groupby("window")):
        q=g.groupby("tau_ms")[["weak","strong","joint"]].median()
        t=q.index.to_numpy().copy()
        t[np.isinf(t)]=800
        for k,label in [("weak","弱端"),("strong","强端"),("joint","共享约束")]:
            ax.plot(t,q[k],".-",label=label)
        ax.set(xscale="log",xlabel="候选振荡时间常数 (ms)",title=f"弱端解调窗 {w} ms",
               xticks=[.25,1,4,14,80,800],xticklabels=["0.25","1","4","14","80","无衰减"])
        ax.axhline(1,color=".5",ls=":",lw=.8)
        ax.legend(fontsize=8)
        ax.grid(alpha=.14)
    axes[0].set_ylabel("训练误差 / 各端单独最小误差")
    fig.savefig(OUT/"shared_oscillator_profile.png",dpi=160)


if __name__=="__main__":
    main()
