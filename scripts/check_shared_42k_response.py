"""Check whether sea dip ripple and the narrow battery marker share evidence."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.signal import periodogram
from scipy.ndimage import maximum_filter1d

from fit_sea_dip_recovery import OUT, shape
from resolve_response_dynamics import FS, channels, segment


def fixed_fit(t,y,f):
    def unpack(p):
        return np.r_[p[:4],f,p[4]]
    sol=least_squares(lambda p:shape(t,unpack(p))-y,
                      [t[-1]*1.7,1,.04,0,170],
                      bounds=([10,.35,-.6,-.6,12],[3000,4,.6,.6,3000]),max_nfev=300)
    return unpack(sol.x)


def spectrum(x):
    block=x.reshape(-1,FS//10)
    f,p=periodogram(block,fs=FS,window="hann",detrend="constant")
    target=(f>=42200)&(f<=42260)
    near=(f>=41500)&(f<=45500)
    med=np.median(p[:,near],axis=0)
    return f[near],med,np.median(np.sqrt(p[:,target].sum(axis=1)*10))*1e6


def line_projection(x,keep):
    w=np.hanning(len(x))*keep
    mid=np.sum(x*w)/w.sum()
    n=4*len(x)
    f=np.fft.rfftfreq(n,1/FS)
    a=np.sqrt(2)*abs(np.fft.rfft((x-mid)*w,n=n))/w.sum()*1e6
    ii=np.flatnonzero((f>=42190)&(f<=42265))
    k=ii[np.argmax(a[ii])]
    bg=(f>=41800)&(f<=42650)&~((f>=42180)&(f<=42280))
    return f[k],a[k],np.median(a[bg])


def main():
    data=pd.read_csv(OUT/"sea_dip_recovery_fits.csv")
    rows, spec, lines, displayed=[],[],[],{}
    for file,g in data.groupby("file"):
        path,=Path("D:/Lab/raw").rglob(file+".tdms")
        with channels(path) as ch:
            base=np.median(segment(ch[11],1,2.8))
            sea=segment(ch[11],5.5,7.7)
            excluded=maximum_filter1d(base-sea>.5,size=41)
            for n in (6,12):
                x=segment(ch[n-1],5.5,7.7)
                for label,keep in [("all",np.ones(len(x),dtype=bool)),("outside",~excluded)]:
                    ff,a,bg=line_projection(x,keep)
                    lines.append(dict(file=file,ch=n,selection=label,retained=keep.mean(),
                                      peak_hz=ff,amplitude_uv=a,neighbor_uv=bg))
            for a,b,phase in [(1,2.8,"pre"),(5.5,7.7,"mid"),(10.5,12.3,"post")]:
                for n in (6,12):
                    f,p,rms=spectrum(segment(ch[n-1],a,b))
                    spec.append(dict(file=file,ch=n,state=phase,rms_uv=rms,
                                     peak_hz=f[np.argmax(p)]))
                    displayed[(file,n,phase)] = (f,p)
            for r in g.itertuples():
                k=round(r.t_s*FS)
                n=round(r.width_us*FS/1e6)+1
                t=np.arange(n)/FS*1e6
                y=(base-ch[11][k:k+n])/r.depth_v
                j=int(n*.6)
                row=dict(file=file,t_s=r.t_s,f_free_khz=r.freq_full_khz,
                         free_full=r.full_rmse,free_holdout=r.ripple_holdout)
                for ff,name in [(42.23,"fixed42"),(43.07,"fixed43")]:
                    p=fixed_fit(t,y,ff)
                    row[name+"_full"]=np.sqrt(np.mean((y-shape(t,p))**2))
                    p=fixed_fit(t[:j],y[:j],ff)
                    row[name+"_holdout"]=np.sqrt(np.mean((y[j:]-shape(t,p)[j:])**2))
                rows.append(row)
    b,=Path("D:/Lab/raw").rglob("20261120152806*.tdms")
    with channels(b) as ch:
        for start,stop,state in [(1,3,"pre"),(5.5,7.5,"mid"),(10.5,12.5,"post")]:
            for n in (6,12):
                x=segment(ch[n-1],start,stop)
                if state=="mid":
                    ff,a,bg=line_projection(x,np.ones(len(x),dtype=bool))
                    lines.append(dict(file="battery",ch=n,selection="all",retained=1,
                                      peak_hz=ff,amplitude_uv=a,neighbor_uv=bg))
                f,p,rms=spectrum(x)
                spec.append(dict(file="battery",ch=n,state=state,rms_uv=rms,
                                 peak_hz=f[np.argmax(p)],max_drop_v=np.median(x)-x.min()))
                displayed[("battery",n,state)]=(f,p)
    tab=pd.DataFrame(rows)
    bands=pd.DataFrame(spec)
    tab.to_csv(OUT/"shared_42k_ripple_tests.csv",index=False,encoding="utf-8-sig")
    bands.to_csv(OUT/"shared_42k_same_record.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(lines).to_csv(OUT/"shared_42k_line_projection.csv",index=False,encoding="utf-8-sig")
    print(pd.DataFrame(lines).round(2).to_string(index=False))
    print(tab.select_dtypes("number").median().round(5).to_string())
    print("42 vs 43 holdout",sum(tab.fixed42_holdout<tab.fixed43_holdout))
    print(bands.to_string(index=False))
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(1,3,figsize=(13,4),layout="constrained")
    ax[0].hist(tab.f_free_khz,bins=22,color="#347b89")
    ax[0].axvline(42.23,color="#b1512d",ls="--",label="电池 CH6：42.23 kHz")
    ax[0].set(title="海试 CH12 回升起伏拟合频率",xlabel="频率 (kHz)",ylabel="回升片段数")
    ax[0].legend(fontsize=8)
    for axis,(fid,n,title) in zip(ax[1:],[("20261130161825.177097-1",6,"海试 CH6 · CH12 同时深下探"),
                                         ("battery",6,"电池标定 CH6 · 同一频段")]):
        for state,color,label in [("pre","#306889","开启前"),("mid","#be5132","开启中"),
                                  ("post","#368067","关闭后")]:
            f,p=displayed[(fid,n,state)]
            axis.plot(f/1000,10*np.log10(p*1e12),lw=1,color=color,label=label)
        axis.axvline(42.23,color=".4",ls="--",lw=.8)
        axis.set(xlim=(41.85,42.65),title=title,xlabel="频率 (kHz)",ylabel="PSD (dB re 1 µV²/Hz)")
        axis.legend(fontsize=8)
    fig.savefig(OUT/"shared_42k_evidence.png",dpi=160)


if __name__=="__main__":
    main()
