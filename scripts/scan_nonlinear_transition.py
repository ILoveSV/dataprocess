"""Compare matched nominal voltage groups and test a past-only phase proxy."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.ndimage import maximum_filter1d
from scipy.signal import periodogram
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from scipy.special import logsumexp

from check_shared_42k_response import OUT, line_projection
from resolve_response_dynamics import FS, channels, segment

RAW=Path("D:/Lab/raw/水塔实验/海试样件_电池标定")


def runs(y,threshold,gap_us=500):
    ab=np.flatnonzero(np.diff(np.r_[False,y>threshold,False])).reshape(-1,2)
    if not len(ab):
        return ab
    keep=np.r_[True,ab[1:,0]-ab[:-1,1]>gap_us*FS/1e6]
    return np.c_[ab[keep,0],ab[np.r_[keep[1:],True],1]]


def features(z,base):
    d=base-z
    blocks=z.reshape(-1,FS//10)
    f,p=periodogram(blocks,fs=FS,window="hann")
    band=(f>=42200)&(f<=42260)
    rms=np.sqrt(10*p[:,band].sum(axis=1))
    events=runs(d,.5)
    smaller=runs(d,.1)
    return dict(rms_uv=np.median(rms)*1e6,dip_rate_hz=len(events)*FS/len(z),
                small_rate_hz=len(smaller)*FS/len(z),occupancy=(d>.5).mean(),
                peak_v=np.max(d),dc_mv=np.median(-d)*1e3)


def matched():
    a=RAW/"2026-11-24_电压对照/阵列"
    b=RAW/"2026-11-25_角度距离对照/阵列/TC1/右前方/1.6m"
    for device in ("TC1","TC2"):
        for v,folder in [(0,"空白背景"),(16.3,"16.3V"),(20.1,"20.1V")]:
            for p in (a/device/folder).glob("*.tdms"):
                yield "11.24 "+device,v,p
    for v in (8,16):
        for p in (b/f"{v}v"/"β0-未密封").glob("*.tdms"):
            yield "11.25 TC1 · 右前方",v,p


def target_rows():
    for series,v,p in matched():
        with channels(p) as ch:
            for i in (6,12):
                c=ch[i-1]
                base=np.median(segment(c,1,2.8))
                for state,a,b in [("pre",1,2.8),("mid",5.5,7.7),("post",10.5,12.3)]:
                    z=segment(c,a,b)
                    n=len(z)//(FS//10)*(FS//10)
                    if n<(FS//10):
                        continue
                    yield dict(series=series,voltage=v,file=p.stem,ch=i,state=state,**features(z[:n],base))


def timing():
    data=pd.read_csv(OUT/"shared_42k_line_projection.csv")
    samples, ticks=[],[]
    for row in data[data.file.ne("battery")&data.ch.eq(6)&data.selection.eq("outside")].itertuples():
        p,=Path("D:/Lab/raw").rglob(row.file+".tdms")
        with channels(p) as ch:
            ref=segment(ch[5],5.5,7.7)
            base=np.median(segment(ch[11],1,2.8))
            d=base-segment(ch[11],5.5,7.7)
        ab=runs(d,.5)
        excluded=maximum_filter1d(d>.5,size=81)
        # Estimate the frequency with held-out initial data, avoiding evaluation events.
        train=int(.55*FS)
        f,_,_=line_projection(ref[:train],~excluded[:train])
        n=len(d)
        times=np.arange(n)/FS
        carrier=np.exp(-2j*np.pi*f*times)
        for k in range(train+int(.045*FS), n-400, 400):
            end=k-140
            start=end-12800
            keep=~excluded[start:end]
            if keep.mean()<.55:
                continue
            w=np.hanning(len(keep))*keep
            x=ref[start:end]
            z=np.sum((x-np.sum(x*w)/w.sum())*w*carrier[start:end])*2/w.sum()
            j=np.searchsorted(ab[:,0],k)
            since=(k-ab[j-1,0])/FS if j else 2.2
            outcome=int(j<len(ab) and ab[j,0]<k+400)
            ticks.append(dict(file=row.file,kind=outcome,log_amp=np.log1p(abs(z)*1e6),
                              log_since=np.log1p(1000*since)))
        for ix in ab[:,0]:
            if ix<train+int(.045*FS) or ix+1>=n:
                continue
            end=ix-int(.00035*FS)
            start=end-int(.032*FS)
            keep=~excluded[start:end]
            if keep.mean()<.55:
                continue
            w=np.hanning(len(keep))*keep
            x=ref[start:end]
            z=np.sum((x-np.sum(x*w)/w.sum())*w*carrier[start:end])*2/w.sum()
            # Case-control times from the same local time and risk set.
            cand=ix+np.rint(np.linspace(-.00024,-.000036,11)*FS).astype(int)
            cand=cand[~excluded[cand]]
            if len(cand)<4:
                continue
            for k in np.r_[ix,cand]:
                phase=np.angle(z*carrier[k].conjugate())
                samples.append(dict(file=row.file,kind=int(k==ix),sample=k,anchor=ix,
                                    amp_uv=abs(z)*1e6,cos=np.cos(phase),sin=np.sin(phase),freq_hz=f))
    return pd.DataFrame(samples),pd.DataFrame(ticks)


def held_scores(t,ticks):
    rows=[]
    for file,a in t.groupby("file"):
        train=t[t.file.ne(file)]
        model=LogisticRegression().fit(train[["cos","sin"]],train.kind)
        a=a.assign(logit=model.decision_function(a[["cos","sin"]]))
        gain=[]
        for _,g in a.groupby("anchor"):
            gain.append(g.loc[g.kind.eq(1),"logit"].iloc[0]-logsumexp(g.logit)+np.log(len(g)))
        train=ticks[ticks.file.ne(file)]
        test=ticks[ticks.file.eq(file)]
        row=dict(file=file,phase_gain=np.mean(gain),phase_auc=roc_auc_score(a.kind,a.logit))
        for name,features in [("history",["log_since"]),("plus_amp",["log_since","log_amp"])]:
            m=make_pipeline(StandardScaler(),LogisticRegression()).fit(train[features],train.kind)
            p=m.predict_proba(test[features])[:,1]
            row[name+"_loss"]=log_loss(test.kind,p)
            row[name+"_auc"]=roc_auc_score(test.kind,p)
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    tab=pd.DataFrame(target_rows())
    tab.to_csv(OUT/"nonlinear_voltage_groups.csv",index=False,encoding="utf-8-sig")
    piv=tab[tab.state.eq("mid")].pivot(index=["series","voltage","file"],columns="ch",
                                      values=["rms_uv","dip_rate_hz","small_rate_hz","occupancy","peak_v"])
    print(piv.groupby(level=[0,1]).median().round(3).to_string())
    t,ticks=timing()
    t.to_csv(OUT/"nonlinear_phase_cases.csv",index=False,encoding="utf-8-sig")
    conditions=held_scores(t,ticks)
    conditions.to_csv(OUT/"nonlinear_held_scores.csv",index=False,encoding="utf-8-sig")
    print(conditions.round(4).to_string(index=False))
    if len(t):
        for name,g in t.groupby("file"):
            print("phase",name,[(i,len(s),round(abs((s.cos+1j*s.sin).mean()),3))
                                for i,s in g.groupby("kind")])
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axs=plt.subplots(1,3,figsize=(13,4.5),layout="constrained")
    for series,g in piv.groupby(level=0):
        volt=g.index.get_level_values("voltage").to_numpy()
        amp=g[("rms_uv",6)].to_numpy()
        rate=g[("dip_rate_hz",12)].to_numpy()
        axs[0].scatter(volt,amp,label=series)
        axs[1].scatter(volt,rate,label=series)
        axs[2].scatter(amp,rate,label=series)
    strong=pd.read_csv(OUT/"shared_42k_same_record.csv")
    amp=strong[(strong.file.ne("battery"))&strong.ch.eq(6)&strong.state.eq("mid")].set_index("file").rms_uv
    for file,u in amp.items():
        path,=Path("D:/Lab/raw").rglob(file+".tdms")
        with channels(path) as ch:
            q=np.median(segment(ch[11],1,2.8))-segment(ch[11],5.5,7.7)
        rate=len(runs(q,.5))/2.2
        axs[1].scatter(16,rate,marker="x",color="#333333",label="11.30 TC1 · 另一角度" if file==amp.index[0] else None)
        axs[2].scatter(u,rate,marker="x",color="#333333",label="11.30 TC1 · 另一角度" if file==amp.index[0] else None)
    axs[0].set(title="名义电压与窄带幅值",xlabel="名义电压 (V)",ylabel="CH6 42.2 kHz 带内 RMS (µV)",yscale="log")
    axs[1].set(title="名义电压与深下探簇",xlabel="名义电压 (V)",ylabel="CH12 深下探簇 / 秒",yscale="symlog")
    axs[2].set(title="幅值与下探是否一起增加",xlabel="CH6 带内 RMS (µV)",ylabel="CH12 深下探簇 / 秒",xscale="log",yscale="symlog")
    for ax in axs:
        ax.legend(fontsize=7)
        ax.grid(alpha=.16)
    fig.savefig(OUT/"nonlinear_voltage_groups.png",dpi=160)


if __name__=="__main__":
    main()
