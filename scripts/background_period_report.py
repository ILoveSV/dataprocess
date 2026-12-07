"""Classify six-panel shapes before verifying raw-rate periodic combs."""
from collections import Counter
import json

import numpy as np
import pandas as pd
from scipy import signal

from background_period_inventory import EXP, OUT, CACHE, NFFT, FS
from shape_plots import draw_row, plt

DF=FS/NFFT


def shape_classes(mean,rms):
    center=np.median(mean,axis=0)
    floor=np.median(rms,axis=0)
    normal=np.median(floor)
    offset=abs(center-np.median(center))
    span=np.ptp(np.quantile(mean,[.05,.95],axis=0),axis=0)
    changes=np.max(abs(np.diff(mean,axis=0)),axis=0)
    bursts=np.max(rms,axis=0)/np.maximum(floor,1e-15)
    result=[]
    for j in range(len(center)):
        if floor[j]<.2*normal:
            mode="flat_or_low_rms"
        elif changes[j]>.02 or bursts[j]>2:
            mode="step_or_burst"
        elif offset[j]>.5:
            mode="offset_or_drift"
        elif floor[j]>3*normal:
            mode="high_rms"
        elif span[j]>.002 or bursts[j]>1.3:
            mode="slow_or_variable"
        else:
            mode="ordinary"
        result.append(dict(shape=mode,offset_v=center[j],rms_mv=floor[j]*1000,
                           mean_span_mv=span[j]*1000,max_step_mv=changes[j]*1000,
                           rms_peak_ratio=bursts[j]))
    return result


def envelope(y):
    """Flag repeating sub-5 Hz behavior, not the kHz carrier."""
    y=signal.detrend(y)
    if not np.any(y):
        return np.nan,np.nan
    n=len(y)
    p=np.abs(np.fft.rfft(y*np.hanning(n)))**2
    k=np.argmax(p[6:])+6 if len(p)>6 else 0
    if not k or not p[k] or k>=.48*n:
        return np.nan,np.nan
    lag=round(n/k)
    if lag<3 or 2*lag>=n//2:
        return np.nan,np.nan
    ac=signal.correlate(y,y,method="fft")[n-1:]
    b=max(1,round(.12*lag))
    strength=min(ac[max(1,lag-b):lag+b+1].max(),ac[2*lag-b:2*lag+b+1].max())/ac[0]
    if strength<.30:
        return np.nan,strength
    return 10*k/n,strength


def peaks(p,df):
    idx=signal.find_peaks(p)[0]
    idx=idx[(idx>=4)&(idx<len(p)-2)]
    strong=idx[np.argsort(p[idx])[::-1][:200]]
    low=idx[(idx*df>=1000)&(idx*df<=20000)]
    low=low[np.argsort(p[low])[::-1][:60]]
    mains=idx[(idx*df>=20)&(idx*df<=1000)]
    mains=mains[np.argsort(p[mains])[::-1][:12]]
    idx=np.sort(np.union1d(np.union1d(strong,low),mains))
    if not len(idx):
        return np.empty((0,3))
    with np.errstate(divide="ignore",invalid="ignore"):
        y=np.log(np.maximum(p[idx[:,None]+[-1,0,1]],1e-30))
        shift=np.nan_to_num(.5*(y[:,0]-y[:,2])/(y[:,0]-2*y[:,1]+y[:,2])).clip(-.5,.5)
    local=np.median(p[idx[:,None]+np.r_[-24:-4,5:25]].reshape(len(idx),-1),axis=1) if idx.min()>=24 and idx.max()<len(p)-25 else np.array([
        np.median(np.r_[p[max(0,k-24):max(0,k-4)],p[k+5:k+25]]) for k in idx])
    snr=10*np.log10(np.maximum(p[idx],1e-30)/np.maximum(local,1e-30))
    return np.column_stack(((idx+shift)*df,p[idx],snr))


def comb(rows):
    rows=rows[rows[:,2]>=13]
    if len(rows)<3:
        return None
    f,z,_=rows.T
    candidates=[]
    for i in np.flatnonzero((f>=1000)&(f<=20000)):
        base=f[i]
        h=np.rint(f/base).astype(int)
        ok=(h>=1)&(h<=36)&(abs(f-h*base)<=np.maximum(9,2*h))
        best={}
        for j in np.flatnonzero(ok):
            if h[j] not in best or z[j]>z[best[h[j]]]:
                best[h[j]]=j
        if len(best)<3 or 1 not in best:
            continue
        js=np.array(list(best.values()))
        if not np.any(h[js]<=4) or not np.any((h[js]>=2)&(h[js]<=6)):
            continue
        # Recheck a shared harmonic slope, using one vote per distinct order.
        refined=float(np.median(f[js]/h[js]))
        if abs(refined-base)>6:
            continue
        good=abs(f[js]-h[js]*refined)<=np.maximum(9,1.5*h[js])
        js=js[good]
        if len(js)<3:
            continue
        weight=np.sum(z[js])/np.sum(z)
        score=weight*(1+.06*min(len(js),12))
        candidates.append((score,refined,weight,sorted(h[js].tolist())))
    return max(candidates,key=lambda item:item[0]) if candidates else None


def inspect_shape(jobs):
    rows=[]
    examples={}
    for r in jobs:
        with np.load(CACHE/f'{r["key"]}.npz') as z:
            m,rms=z["mean"],z["rms"]
        for j,x in enumerate(shape_classes(m,rms)):
            if x["shape"]=="ordinary":
                hz,ac=envelope(m[:,j])
            else:
                hz,ac=np.nan,np.nan
            rr=dict(key=r["key"],day=r["day"],detector=r["detector"],family=r["family"],
                    label=r["label"],group=r["group"],ch=j+1,envelope_hz=hz,envelope_acf=ac,**x)
            rows.append(rr)
            slot=r["detector"],x["shape"]
            if slot not in examples or (r["family"]=="pump" and examples[slot][0]["family"]!="pump"):
                examples[slot]=(r,j,m[:,j],rms[:,j])
    shape=pd.DataFrame(rows)
    shape.to_csv(OUT/"shape_classes.csv",index=False,encoding="utf-8-sig")
    for detector in ("TC1","TC2"):
        select=[(kind,row) for (tc,kind),row in examples.items() if tc==detector]
        fig,axes=plt.subplots(len(select),6,figsize=(19,2+2.25*len(select)),squeeze=False,layout="constrained")
        labels={"ordinary":"常规","step_or_burst":"跳变／突发","offset_or_drift":"偏置／漂移",
                "high_rms":"高波动","flat_or_low_rms":"近似平线","slow_or_variable":"缓变／不稳"}
        for ax,(kind,(r,j,m,rms)) in zip(axes,select):
            draw_row(ax,m*1000,rms*1000,f'{labels[kind]} CH{j+1}\n{r["day"]}',"#19788c",report=False)
        fig.suptitle(f"{detector} 背景六联图 · 先分形态，再查频率")
        fig.savefig(OUT/f"{detector}_six_shapes.png",dpi=130)
        plt.close(fig)
    return shape,examples


def frequency_blocks(power,n,df=DF):
    quarters=[]
    top=[]
    for i in np.flatnonzero(n):
        pp=peaks(power[i],df)
        c=comb(pp)
        if c and c[2]>=.12:
            quarters.append((i,c))
        mains=pp[(abs(pp[:,0]-50)<=3)&(pp[:,2]>=13)]
        top.append((i,pp[np.argsort(pp[:,1])[::-1][:15]],mains))
    # Group stage-level frequencies; a chain may drift modestly within one record.
    best=[]
    for i,c in quarters:
        q=[(j,v) for j,v in quarters if abs(v[1]-c[1])<=max(18,.005*c[1])]
        if (len(q),sum(v[0] for _,v in q))>(len(best),sum(v[0] for _,v in best)):
            best=q
    return best,top


def survey(jobs,shapes):
    out,all_peaks,low_lines=[],[],[]
    for rec in jobs:
        key=rec["key"]
        with np.load(CACHE/f"{key}.npz") as z:
            power,counts=z["power"],z["counts"]
            df=float(z["df"]) if "df" in z else DF
        for j in range(power.shape[1]):
            matched,top=frequency_blocks(power[:,j],counts,df)
            n=len(matched)
            hz=[v[1] for _,v in matched]
            hc=Counter(h for _,v in matched for h in v[3])
            mains=[r[0,0] for _,_,r in top if len(r)]
            out.append(dict(key=key,ch=j+1,frequency_hz=np.median(hz) if n else np.nan,
                            min_hz=min(hz) if n else np.nan,max_hz=max(hz) if n else np.nan,
                            total_quarters=len(top),matched_quarters=n,
                            verified=n>=3,orders=";".join(str(h) for h in sorted(hc) if hc[h]>=max(1,n//2)),
                            line50_quarters=len(mains),line50_hz=np.median(mains) if mains else np.nan))
            for quarter,p,_ in top:
                for rank,x in enumerate(p,1):
                    all_peaks.append((key,j+1,quarter+1,rank,x[0],x[2]))
            power_low = [(i,peaks(power[i,j,:int(1200/df)],df)) for i in np.flatnonzero(counts)]
            pool = [(i,f,db) for i,p in power_low for f,_,db in p if 20<=f<=1000 and db>=13]
            accepted=[]
            for _,f,db in sorted(pool,key=lambda x:-x[2]):
                if any(abs(f-v)<=1.5*df for v in accepted):
                    continue
                near = {i: min((a for a in pool if a[0]==i),key=lambda a:abs(a[1]-f))
                        for i in {a[0] for a in pool}}
                hits=[a for a in near.values() if abs(a[1]-f)<=1.5*df]
                if len(hits)>=3:
                    accepted.append(f)
                    low_lines.append(dict(key=key,ch=j+1,frequency_hz=np.median([a[1] for a in hits]),
                                          local_db=np.median([a[2] for a in hits]),quarters=len(hits)))
    df=shapes.merge(pd.DataFrame(out),on=["key","ch"],validate="one_to_one")
    df.to_csv(OUT/"per_record_fundamentals.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(all_peaks,columns=["key","ch","quarter","rank","frequency_hz","local_db"]).to_csv(
        OUT/"strong_peaks.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(low_lines).to_csv(OUT/"stable_20_to_1000_hz_lines.csv",index=False,encoding="utf-8-sig")
    groups=[]
    for group,x in df.groupby(["detector","day","family","label","ch"]):
        v=x[x.verified].frequency_hz
        groups.append(dict(zip(["detector","day","family","label","ch"],group),records=len(x),
                           verified=len(v),f_med_hz=v.median(),f_min_hz=v.min(),f_max_hz=v.max(),
                           stable_line50=int((x.line50_quarters>=3).sum())))
    pd.DataFrame(groups).to_csv(OUT/"by_day_channel.csv",index=False,encoding="utf-8-sig")
    return df


def archive_cases():
    for p in sorted(EXP.glob("20260811*/exact_archive/bkg*")):
        if not (p/"COMPLETE").is_file():
            continue
        meta=json.loads((p/"metadata.json").read_text("utf-8"))
        name=p.name.split("__",1)[1]
        key=name[:14]+"_archive"
        if not (CACHE/f"{key}.npz").exists():
            with np.load(p/"envelopes.npz") as z:
                m,r=z["slow_mean_boxcar"],z["broadband_rms"]
            with np.load(p/"welch.npz") as z:
                f=z["frequency_hz"]
                n=z["epoch_segment_count"].reshape(4,2)
                pxx=z["epoch_psd_mean"].reshape(4,2,12,-1)
                power=(pxx*n[:,:,None,None]).sum(1)/n.sum(1)[:,None,None]
            with np.load(p/"raw_snippets.npz") as z:
                ex=z["centered_v"][0,:4000]
            np.savez(CACHE/f"{key}.npz",mean=m,rms=r,example=ex,power=power.astype("float32"),
                     counts=n.sum(1),df=f[1]-f[0])
        yield dict(key=key,paths=[meta["source_path"]],detector="TC2",family="cathodic",
                   label="BG_ARCHIVE",day="2026-08-11",seconds=meta["duration_s"],
                   group=p.parent.parent.name,stop_prefix=False,trim_source="exact_archive")


def native_views(df):
    for detector in ("TC1","TC2"):
        q=df[(df.detector==detector)&df.verified&(df["shape"]=="ordinary")]
        if q.empty:
            continue
        key=q.groupby("key").size().idxmax()
        r=q[q.key==key].sort_values("ch")
        fig,axes=plt.subplots(3,4,figsize=(13,7),layout="constrained")
        with np.load(CACHE/f"{key}.npz") as z:
            ex=z["example"]
        for j,ax in enumerate(axes.flat,1):
            line=r[r.ch==j]
            if line.empty:
                ax.axis("off")
                continue
            y=ex[:400,j-1].astype(float)
            ax.plot(np.arange(len(y))/FS*1000,(y-y.mean())*1e3,lw=.7)
            ax.set(title=f"CH{j} · {line.iloc[0].frequency_hz/1000:.3f} kHz",xlabel="ms",ylabel="mV")
        fig.suptitle(f"{detector} 背景原采样波形 · 1 ms 示意 · {key}")
        fig.savefig(OUT/f"{detector}_native_period.png",dpi=150)
        plt.close(fig)


def across_days(data):
    chosen=data[data.verified].copy()
    date=sorted(chosen.day.unique())
    cmap=plt.get_cmap("tab20")
    fig,axes=plt.subplots(2,1,figsize=(13,8),layout="constrained",sharex=True)
    for detector,ax in zip(("TC1","TC2"),axes):
        q=chosen[chosen.detector==detector]
        for i,(day,g) in enumerate(q.groupby("day")):
            ax.scatter(g.ch+np.linspace(-.22,.22,len(date))[date.index(day)],
                       g.frequency_hz/1000,s=17,alpha=.50,color=cmap(date.index(day)),label=day)
        ax.set(title=f"{detector} · 每点一份记录的基频",ylabel="基频 (kHz)",xticks=range(1,13))
        ax.legend(ncol=6,fontsize=7,loc="best")
    axes[-1].set_xlabel("采集通道")
    fig.savefig(OUT/"fundamentals_by_day.png",dpi=150)
    plt.close(fig)


def fingerprint(data):
    rows=[]
    daily=[]
    for tc,baseline in [("TC1","2026-06-17"),("TC2","2026-08-06")]:
        d = data[(data.detector==tc)&data.verified & ~data.ch.isin([8] if tc=="TC2" else [])]
        ref=d[d.day==baseline].groupby("ch").frequency_hz.median()
        for key,g in d.groupby("key"):
            h=g.set_index("ch").frequency_hz.div(ref).dropna()
            if len(h)<6:
                continue
            ratio=h.median()
            resid=abs(h/ratio-1)*100
            rows.append(dict(detector=tc,day=g.day.iloc[0],key=key,reference_day=baseline,
                             n_ch=len(h),common_scale=ratio,median_residual_pct=resid.median(),
                             max_residual_pct=resid.max()))
        for day,g in d.groupby("day"):
            for ch,f in g.groupby("ch").frequency_hz.median().items():
                daily.append(dict(detector=tc,day=day,ch=ch,record_median_hz=f))
    pd.DataFrame(rows).to_csv(OUT/"common_drift_fingerprint.csv",index=False)
    pd.DataFrame(daily).to_csv(OUT/"daily_fingerprints.csv",index=False)
    selected=data[data.verified].assign(regime=lambda x:np.where(
        x.detector=="TC1","TC1",np.where(x.day=="2026-05-12","TC2_May","TC2_later")))
    (selected.groupby(["regime","ch"]).frequency_hz
     .agg(records="size",min_hz="min",median_hz="median",max_hz="max")
     .to_csv(OUT/"verified_ranges.csv",encoding="utf-8-sig"))


def short_acf(data):
    """Independent time-domain check at the inferred period in a native excerpt."""
    rows=[]
    for key,d in data[data.verified].groupby("key"):
        with np.load(CACHE/f"{key}.npz") as z:
            x=z["example"].astype(float)
        for r in d.itertuples(index=False):
            period=FS/r.frequency_hz
            halves=np.array_split(x[:,r.ch-1],2)
            y=[]
            for h in halves:
                h=h-h.mean()
                scale=np.dot(h,h)
                values=[]
                ac=signal.correlate(h,h,method="fft")[len(h)-1:]
                for order in (1,2,3):
                    p=round(order*period)
                    values.append(ac[max(1,p-2):p+3].max()/scale if scale else np.nan)
                y.append(values)
            rows.append(dict(key=key,detector=r.detector,day=r.day,ch=r.ch,
                             period1_acf_min=min(y[0][0],y[1][0]),
                             period2_acf_min=min(y[0][1],y[1][1]),
                             period3_acf_min=min(y[0][2],y[1][2])))
    pd.DataFrame(rows).to_csv(OUT/"raw_snippet_repeat.csv",index=False)


def main():
    jobs=json.loads((OUT/"inventory.json").read_text("utf-8"))
    missing=[j["key"] for j in jobs if not (CACHE/f'{j["key"]}.npz').is_file()]
    if missing:
        raise ValueError(f"{len(missing)} missing source caches")
    jobs.extend(archive_cases())
    (OUT/"analyzed_sources.json").write_text(json.dumps(jobs,ensure_ascii=False,indent=2),encoding="utf-8")
    shapes,_=inspect_shape(jobs)
    print("Six-panel shape classes complete.",flush=True)
    df=survey(jobs,shapes)
    native_views(df)
    across_days(df)
    fingerprint(df)
    short_acf(df)


if __name__=="__main__":
    main()
