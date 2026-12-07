"""Separate the narrow-line estimator response from candidate output dynamics."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.ndimage import maximum_filter1d
from scipy.optimize import least_squares
from scipy.signal import fftconvolve

from resolve_response_dynamics import FS, ROOT, channels, segment
from scan_nonlinear_transition import runs
from check_shared_42k_response import OUT, line_projection

DT=.002
GRID=np.arange(-.8,.801,DT)


def indexed():
    paths={}
    for p in Path("D:/Lab/raw").rglob("*.tdms"):
        if p.name.startswith("20261120"):
            paths.setdefault(int(p.name[8:14]),[]).append(p)
    return paths


def battery():
    edges=pd.read_csv(ROOT/"analysis/battery_20261120/ch8_edges.csv")
    paths=indexed()
    rows=[]
    for tag,g in edges.groupby("tag"):
        g=g.sort_values("time_s")
        plist=paths.get(tag,[])
        if len(plist)!=1:
            continue
        with channels(plist[0]) as ch:
            c=ch[5]
            for edge in g.itertuples():
                on=edge.delta_mv<0
                s=edge.time_s
                if s<2 or (s+2)*FS>len(c):
                    continue
                a,b=(s+.65,s+1.85) if on else (s-1.85,s-.65)
                q=segment(c,a,b)
                f,_,_=line_projection(q,np.ones(len(q),dtype=bool))
                x=segment(c,s-1,s+1)
                x=x-x.mean()
                clock=np.arange(len(x))/FS-1
                mixed=2*x*np.exp(-2j*np.pi*f*clock)
                for win in (25,50,100):
                    w=np.hanning(round(win/1000*FS)+1)
                    w/=w.sum()
                    y=fftconvolve(mixed,w,mode="same")[np.rint((GRID+1)*FS).astype(int)]
                    ylow=np.median(abs(y[(GRID<-.5) if on else (GRID>.5)]))
                    yhigh=np.median(abs(y[(GRID>.5) if on else (GRID<-.5)]))
                    if yhigh-ylow<2e-6:
                        continue
                    # A reference direction from the high plateau, not from the transition.
                    phase=np.angle(np.mean(y[(GRID>.50) if on else (GRID<-.50)]))
                    z=y*np.exp(-1j*phase)
                    if on:
                        yy=(abs(y)-ylow)/(yhigh-ylow)
                    else:
                        yy=(yhigh-abs(y))/(yhigh-ylow)
                    for t,aa,zz in zip(GRID,yy,z):
                        rows.append((tag,s,"on" if on else "off",win,t,aa,
                                     zz.real*1e6,zz.imag*1e6,f))
    return pd.DataFrame(rows,columns="file edge direction window_ms t_s norm real_uv imag_uv f_hz".split())


def response(t,shift,tau,window_ms):
    # Integrate exactly the corresponding continuous Hann estimator response.
    h=window_ms/2000
    q=np.linspace(-h,h,101)
    w=(1+np.cos(np.pi*q/h))
    dt=t[:,None]-shift-q[None,:]
    z=(dt>=0).astype(float) if tau==0 else -np.expm1(-np.maximum(dt,0)/tau)
    return np.sum(z*w,axis=1)/w.sum()


def fits(d):
    scores, curves=[],[]
    for (kind,win),v in d.groupby(["direction","window_ms"]):
        w=v.groupby(["file","t_s"]).norm.median().unstack(0)
        t=w.index.to_numpy()
        region=abs(t)<.42
        for file in w:
            z=w.drop(columns=file).median(axis=1).to_numpy()
            hit=w[file].to_numpy()
            # Smooth sub-grid step evaluation without changing the plotted reference.
            delta=np.arange(-.25,.251,.002)
            truth=np.array([response(t[region],s,0,win) for s in delta])
            best=np.argmin(np.mean((truth-z[region])**2,axis=1))
            s=delta[best]
            p=least_squares(lambda p:response(t[region],p[0],p[1],win)-z[region],
                            [s,.02],bounds=([-.25,.0002],[.25,.45])).x
            e0=np.sqrt(np.mean((truth[best]-hit[region])**2))
            e1=np.sqrt(np.mean((response(t[region],*p,win)-hit[region])**2))
            scores.append((kind,win,file,s,*p,e0,e1))
        z=w.median(axis=1).to_numpy()
        err=np.mean((truth-z[region])**2,axis=1)
        s=delta[np.argmin(err)]
        p=least_squares(lambda p:response(t[region],p[0],p[1],win)-z[region],
                        [s,.02],bounds=([-.25,.0002],[.25,.45])).x
        curves.append((kind,win,t,z,response(t,s,0,win),response(t,*p,win)))
    return pd.DataFrame(scores,columns="direction window_ms file step_offset exp_offset tau err_step err_exp".split()),curves


def sea(with_neighbors=False):
    ll=pd.read_csv(OUT/"shared_42k_line_projection.csv")
    ll=ll[ll.ch.eq(12)&ll.selection.eq("outside")&ll.file.ne("battery")]
    rows=[]
    for e in ll.itertuples():
        p,=Path("D:/Lab/raw").rglob(e.file+".tdms")
        with channels(p) as ch:
            base=np.median(segment(ch[11],1,2.8))
            y=segment(ch[11],5.5,7.7)
            z=segment(ch[5],5.5,7.7)
        dep=base-y
        ev=runs(dep,.5)
        mask=maximum_filter1d(dep>.5,size=81)
        phase=np.exp(-2j*np.pi*e.peak_hz*np.arange(len(y))/FS)
        for a,b in ev:
            # Compare two disjoint and symmetric lag windows; avoid the event and guard.
            if a<12000 or b+12000>=len(y) or b-a>800:
                continue
            pair=[slice(a-9000,a-1000),slice(b+1000,b+9000)]
            shift=24000
            ctrl=[slice(q.start-shift,q.stop-shift) for q in pair]
            if ctrl[0].start<0:
                continue
            for lbl,parts in [("event",pair),("control",ctrl)]:
                if min((~mask[q]).mean() for q in parts)<.85:
                    continue
                for i,x in [(6,z),(12,y)]:
                    est=[]
                    for q in parts:
                        w=np.hanning(8000)*(~mask[q])
                        v=x[q]
                        demod=2*(v-np.sum(v*w)/w.sum())*w*phase[q]/w.sum()
                        if with_neighbors:
                            tt=np.arange(len(v))/FS
                            offsets=np.r_[np.arange(-600,-149,50),np.arange(150,601,50)]
                            noise=np.median([abs(np.sum(demod*np.exp(-2j*np.pi*f*tt)))
                                             for f in offsets])
                            est.append((demod.sum(),noise))
                        else:
                            est.append(demod.sum())
                    if with_neighbors:
                        (left,nleft),(right,nright)=est
                        snr=(20*np.log10(max(abs(left),1e-20)/max(nleft,1e-20)),
                             20*np.log10(max(abs(right),1e-20)/max(nright,1e-20)))
                    else:
                        left,right=est
                        snr=()
                    rows.append((e.file,a,i,lbl,abs(left)*1e6,abs(right)*1e6,
                                 np.angle(right*left.conjugate(),deg=True),*snr))
    columns="file anchor ch kind before_uv after_uv phase_deg".split()
    return pd.DataFrame(rows,columns=columns+(["snr_before_db","snr_after_db"] if with_neighbors else []))


def main():
    d=battery()
    f,curves=fits(d)
    p=sea()
    for name,tab in [("battery_envelope",d),("battery_envelope_fit",f),("sea_line_around_event",p)]:
        tab.to_csv(OUT/(name+".csv"),index=False,encoding="utf-8-sig")
    print("edges",d[["file","edge","direction"]].drop_duplicates().groupby("direction").size())
    print("files",d.file.nunique())
    print(f.groupby(["direction","window_ms"])[["step_offset","exp_offset","tau","err_step","err_exp"]].median().round(4))
    print(p.groupby(["ch","kind"])[["before_uv","after_uv","phase_deg"]].agg(["size","median"]).round(2))
    p["amp_db"]=20*np.log10(p.after_uv/p.before_uv)
    p["abs_phase"]=abs(p.phase_deg)
    comp=p.pivot(index=["file","anchor","ch"],columns="kind",values=["amp_db","abs_phase"]).dropna()
    print("same spacing matched")
    print(comp.groupby("ch").agg(["size","median"]).round(2).to_string())
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(1,2,figsize=(11.2,4),layout="constrained",sharey=True)
    for kind,win,t,z,s,e in curves:
        x=ax[0 if kind=="on" else 1]
        c={25:"#6b8aa8",50:"#28765d",100:"#a05c39"}[win]
        x.plot(t,z,color=c,lw=1,alpha=.9,label=f"{win} ms 实测")
        if win==50:
            x.plot(t,s,"--",color="#222",label="阶跃＋窗口")
            x.plot(t,e,":",color="#8b4383",label="一阶过程＋窗口")
        x.set(xlim=(-.42,.42),xlabel="距 CH8 参考边沿 (s)",title="建立" if kind=="on" else "消退")
        x.grid(alpha=.15)
    ax[0].set_ylabel("归一化包络变化")
    for x in ax:
        x.legend(fontsize=8)
    fig.savefig(OUT/"battery_envelope_dynamics.png",dpi=160)
    fig,ax=plt.subplots(1,2,figsize=(11.2,3.7),layout="constrained",sharey=True)
    for kind,g in d[d.window_ms.eq(50)].groupby("direction"):
        y=g.groupby(["file","t_s"])[["real_uv","imag_uv"]].median().groupby("t_s").median()
        a=ax[0 if kind=="on" else 1]
        a.plot(y.index,y.real_uv,label="同相",color="#25745d")
        a.plot(y.index,y.imag_uv,label="正交",color="#975477")
        a.axvline(0,color=".5",ls="--",lw=.8)
        a.set(xlim=(-.32,.32),xlabel="距 CH8 参考边沿 (s)",title="建立" if kind=="on" else "消退")
        a.grid(alpha=.15)
        a.legend()
    ax[0].set_ylabel("高平台相位对齐后的复包络 (µV)")
    fig.savefig(OUT/"battery_envelope_iq.png",dpi=160)


if __name__=="__main__":
    main()
