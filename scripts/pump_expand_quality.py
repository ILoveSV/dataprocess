"""Index verified pump studies and render per-acquisition six-plot QC."""
import json
from hashlib import sha256
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import signal, stats

from pump_comb_crossday import ROOT, CHANNELS, FS, labels, BANDS, comb_clip, load_v2
from shape_plots import plt

OUT = ROOT/"analysis/pump_expanded_20261130"
LAB = Path("E:/Lab/raw")
CAT = ROOT/"experiments/lab_metadata/local_inventory_20261123/records.csv"
DATES = {"26.5.12":"20260512","0617":"20260617","26.7.31":"20260731",
         "26.8.6":"20260806","11.11":"20261111","11.12":"20261112"}
V2 = None
QC_VERSION = 2
CACHE_MAP = None


def inventory():
    d=pd.read_csv(CAT,low_memory=False).fillna("")
    paths={}
    for p in sorted(LAB.rglob("*.tdms")):
        paths.setdefault(p.name,[]).append(p)
    rows=[]
    for r in d[d.family.eq("pump")].itertuples():
        candidates=[p for p in paths.get(r.filename,[]) if p.relative_to(LAB).parts[0]==r.batch
                    and p.stat().st_size==int(r.bytes)]
        assert len(candidates)==1, (r.filename,candidates)
        date=DATES[r.batch]
        ref="|".join(str(x) for x in (date,r.detector,r.distance_nominal_m,r.arrangement))
        unit=r.folder_label if r.batch=="26.5.12" else r.filename
        rows.append(dict(id=r.record_id,file=r.filename,path=str(candidates[0]),date=date,batch=r.batch,
                         detector=r.detector,case=r.case,folder=r.folder_label,condition=r.condition,
                         reference=ref,unit=unit,bytes=int(r.bytes)))
    source=ROOT/"experiments/20260921_switching/inventory.json"
    for r in json.loads(source.read_text(encoding="utf-8")):
        p=Path(r["path"])
        assert p.stat().st_size==r["bytes"]
        serials={c["name"].split("Mod")[0] for c in r["channels"]}
        detector={frozenset({"cDAQ9188-1B5105D"}):"TC2",
                  frozenset({"cDAQ9188-1855C19"}):"TC1"}.get(frozenset(serials),"unknown")
        rows.append(dict(id=sha256(p.name.encode()).hexdigest()[:20],file=p.name,path=str(p),
                         date="20260921",batch="9.21",detector=detector,case=p.parent.name,
                         folder=p.parent.name,condition="DYNAMIC",reference="",unit=p.name,bytes=r["bytes"]))
    pd.DataFrame(rows).to_csv(OUT/"inventory.csv",index=False)
    selected={r["file"] for r in rows}
    directory_groups={}
    for name,locations in paths.items():
        for p in locations:
            q=p.relative_to(LAB)
            if name in selected and q.parts[0]!="project":
                continue
            if name in selected:
                status="alternate_copy_not_counted"
            elif q.parts[0]=="11.11" and q.parts[1]=="back":
                status="excluded_nov10_previous_day"
            elif q.parts[0] in {"8.11","8.11.2","11.17加盐"}:
                status="known_nonpump"
            else:
                status="needs_identity"
            directory_groups.setdefault((str(q.parent),status),[]).append(name)
    pd.DataFrame([dict(folder=k[0],status=k[1],files=len(v),first_file=min(v),last_file=max(v))
                  for k,v in sorted(directory_groups.items())]).to_csv(OUT/"other_folders.csv",index=False,encoding="utf-8-sig")
    return rows


def full_shape(td, channels, ch, fs):
    obj=channels[ch-1]
    n=int(round(.1*fs))
    block_n=25*n
    means=[]; deviations=[]; identical=0; tail=0; last=None
    low=np.inf; high=-np.inf
    for a in range(0,len(obj),block_n):
        x=np.asarray(obj[a:min(a+block_n,len(obj))],dtype=np.float64)
        if not np.isfinite(x).all():
            raise ValueError(f"CH{ch}: non-finite samples")
        low=min(low,x.min());high=max(high,x.max())
        cuts=np.r_[0,1+np.flatnonzero(x[1:]!=x[:-1]),len(x)]
        inter=tail+(cuts[1] if x[0]==last else 0)
        s=int(np.diff(cuts).max())
        identical=max(identical,s,inter)
        tail=(tail+len(x)) if len(cuts)==2 and x[0]==last else len(x)-cuts[-2]
        last=x[-1]
        if len(x)>=n:
            y=x[:len(x)//n*n].reshape(-1,n)
            means.extend(y.mean(axis=1));deviations.extend(y.std(axis=1))
    return np.asarray(means),np.asarray(deviations),identical,low,high


def form_plot(fig_axes,m,r,ch):
    color="#146F6A"; ax=fig_axes
    t=(np.arange(len(m))+.5)/10
    ax[0].plot(t,m*1000,lw=.65,color=color)
    ax[0].set(ylabel=f"CH{ch} (mV)",xlabel="时间 (s)",title="顺序图 · 0.1 s 均值")
    ax[1].scatter(m[:-1]*1000,m[1:]*1000,s=3,color=color)
    ax[1].set(title="滞后 1 窗",xlabel="前窗 (mV)",ylabel="后窗 (mV)")
    ax[2].hist(m*1000,bins=min(36,max(6,len(m)//3)),color=color)
    ax[2].set(title="直方图",xlabel="mV")
    q,z=stats.probplot(m*1000,fit=False)
    ax[3].scatter(q,z,s=3,color=color)
    ax[3].set(title="正态概率图",xlabel="理论分位数",ylabel="mV")
    v=m-m.mean()
    ac=signal.correlate(v,v,method="fft")[len(v)-1:][:81]
    if ac[0]>0:
        ax[4].plot(np.arange(len(ac))/10,ac/ac[0],color=color,lw=.7)
    ax[4].set(title="均值序列 ACF",xlabel="滞后 (s)")
    ax[5].plot(t,r*1000,lw=.65,color=color)
    ax[5].set(title="0.1 s 窗内 RMS",xlabel="时间 (s)",ylabel="mV")
    for a in ax:
        a.ticklabel_format(style="plain",useOffset=False)


def cached_shape(row,duration):
    global CACHE_MAP
    if CACHE_MAP is None:
        CACHE_MAP={}
        for pattern in ("2026111?_pump/cache/*/metadata.json","20260731/**/exact_archive/*/metadata.json",
                        "20260806/exact_archive/*/metadata.json"):
            for meta in (ROOT/"experiments").glob(pattern):
                j=json.loads(meta.read_text(encoding="utf-8"))
                name=Path(j.get("source",j.get("source_path",""))).name
                CACHE_MAP[(name,j.get("bytes",j.get("source_size_bytes")))]=(meta.parent,j)
        for p in (ROOT/"experiments/20260921_switching/cache").glob("g*.npz"):
            with np.load(p) as z:
                j=json.loads(z["meta"].item())
            CACHE_MAP[(Path(j["source"]).name,j["source_bytes"])]=(p,j)
    entry=CACHE_MAP.get((row["file"],row["bytes"]))
    if not entry:return None
    p,j=entry
    if p.is_file():
        cache=p
    elif row["date"].startswith("202611"):
        cache=p/"features.npz"
    else:
        cache=p/"envelopes.npz"
    with np.load(cache) as z:
        key="slow_mean_boxcar" if "slow_mean_boxcar" in z else "slow_mean"
        m,r=z[key],z["broadband_rms"]
        if "envelope_rate_hz" in z and float(z["envelope_rate_hz"])!=10:return None
    if m.shape!=r.shape or m.shape[1]!=12 or abs(len(m)-int(duration*10))>10:
        return None
    h=j.get("health")
    if h is None:h=json.loads((p/"health.json").read_text(encoding="utf-8"))
    return m,r,h,cache


def extract_record(row):
    global V2
    folder=OUT/"records"
    stem=folder/row["id"]
    outcome=stem.with_suffix(".json")
    version=QC_VERSION+1 if row["batch"]=="9.21" else QC_VERSION
    if outcome.exists() and json.loads(outcome.read_text(encoding="utf-8")).get("qc_version")==version:
        return
    meta=dict(row,qc_version=version)
    qc=[];features=[]
    try:
        with TdmsFile.open(row["path"]) as td:
            g,=td.groups()
            channels=g.channels()
            lengths=[len(c) for c in channels]
            dt=[c.properties["wf_increment"] for c in channels]
            if (len(channels)!=12 or len(set(lengths))!=1 or not np.allclose(dt,1/FS,rtol=1e-6,atol=0)
                    or td.file_status.incomplete_final_segment):
                raise ValueError("TDMS channel count, length, increment or final segment")
            duration=lengths[0]/FS
            shapes={}
            prior=cached_shape(row,duration)
            for ch in CHANNELS:
                try:
                    problems=[]
                    if prior:
                        mm,rr,hh,cache=prior
                        h=hh[ch-1]
                        m,r=mm[:,ch-1],rr[:,ch-1]
                        lo=h.get("minimum",h.get("minimum_v"))
                        hi=h.get("maximum",h.get("maximum_v"))
                        s=None
                        if row["batch"]=="9.21":
                            with np.load(cache) as z:
                                health_summary=json.loads(z["meta"].item())["quality"][ch-1]
                        else:
                            health_summary=h
                        if health_summary.get("automatic_bad") or health_summary.get("automatic_suspect"):
                            problems.append("prior_channel_qc")
                        if h.get("nonfinite_fraction",0)>0 or not np.isfinite(m).all() or not np.isfinite(r).all():
                            problems.append("nonfinite")
                        if h.get("clip_fraction",0)>0:problems.append("prior_clip")
                        if h.get("flat_difference_fraction",0)>.95:problems.append("near_flat")
                    else:
                        m,r,s,lo,hi=full_shape(td,channels,ch,FS)
                    if len(m)<5: problems.append("short")
                    if s is not None and s>=400: problems.append("identical_ge_1ms")
                    if np.min(r,initial=np.inf)==0: problems.append("flat_100ms")
                    if lo is not None and hi is not None and max(abs(lo),abs(hi))>=9.95:
                        problems.append("near_input_limit")
                    if np.median(r)<1e-5: problems.append("very_low_rms")
                    shapes[ch]=(m,r)
                    qc.append(dict(ch=ch,repeated=s,rms_median=float(np.median(r)),vmin=lo,vmax=hi,
                                   reasons=";".join(problems),shape_source=str(cache) if prior else "raw"))
                except ValueError as e:
                    qc.append(dict(ch=ch,reasons=str(e)))
        fig,axs=plt.subplots(len(CHANNELS),6,figsize=(14,5.5))
        fig.subplots_adjust(left=.055,right=.99,bottom=.09,top=.86,wspace=.62,hspace=.94)
        fig.suptitle(f"{row['batch']} · {row['folder']} · {row['file']} · {row['detector']}",fontsize=12)
        for a,q in zip(axs,qc):
            if q["ch"] in shapes and len(shapes[q["ch"]][0])>=2:
                form_plot(a,*shapes[q["ch"]],q["ch"])
            a[0].set_title(f"CH{q['ch']} · "+("待核验" if q["reasons"] else "形态预检未触发"))
        fig.savefig(stem.with_suffix(".png"),dpi=83)
        plt.close(fig)
        good=tuple(q["ch"] for q in qc if not q["reasons"])
        if len(good)<2:
            raise ValueError("fewer than two eligible modeled channels")
        starts=np.arange(0,int(duration//5)*5,5,dtype=float)
        if row["condition"]=="DYNAMIC":
            if row["date"]=="20260921":
                intervals=([(5,25,"STOP"),(42,57,"RUN50"),(72,87,"RUN30"),(97,117,"STOP")]
                           if row["case"]=="111" else [(5,35,"STOP"),(52,77,"RUN50"),(87,117,"STOP")])
                st=np.full(len(starts),"UNKNOWN",dtype="U10")
                for lo,hi,name in intervals:st[(starts>=lo)&(starts+5<=hi)]=name
            else:
                st,_=labels(row["case"],row["date"],starts,duration,guard=0)
        else:
            if duration>45 and not row["date"].startswith("202611"):
                starts=starts[np.r_[0,1,np.arange(2,len(starts),3)]]
            if row["batch"]=="0617":
                starts=np.arange(1.25,duration-.60,2.5)-2.5
            elif len(starts)==0:
                starts=np.array([duration/2-2.5])
            st=np.full(len(starts),row["condition"])
        pilot=ROOT/"analysis/pump_comb_crossday_20261130"
        case=row["case"]
        if case=="3-2":
            case="3-2_early" if row["file"].startswith("20261111231719") else "3-2_late"
        pre=pilot/f"{row['date']}_{case}.csv"
        if row["date"].startswith("202611") and pre.is_file():
            for q in pd.read_csv(pre).itertuples():
                if q.ch in good and q.state!="UNKNOWN":
                    for b in range(3):
                        features.append(dict(ch=q.ch,center_s=q.start_s+2.5,state=q.state,band=b,
                                             raw=getattr(q,f"raw{b}"),clean=getattr(q,f"clean{b}")))
            starts=[]
        if V2 is None:V2=load_v2()
        for a,state in zip(starts,st):
            if state=="UNKNOWN":continue
            length=min(1.2,np.floor(duration*1000)/1000-.002)
            raw,res,fail,_=comb_clip(V2,"pump",Path(row["path"]),a+2.5-length/2,length,good)
            trim=40000 if length>=1.2 else 20000
            f,p=signal.welch(np.stack((raw,res))[:,:,trim:-trim],fs=FS,nperseg=40000,axis=-1)
            for i,ch in enumerate(good):
                if ch in fail:continue
                for b,(lo,hi) in enumerate(BANDS):
                    mask=(f>=lo)&((f<hi) if hi<200000 else (f<=hi))
                    features.append(dict(ch=ch,center_s=a+2.5,state=state,band=b,
                                         raw=10*np.log10(max(p[0,i,mask].sum()*10,1e-30)),
                                         clean=10*np.log10(max(p[1,i,mask].sum()*10,1e-30))))
        if features:
            pd.DataFrame(features).to_csv(stem.with_suffix(".csv"),index=False)
        meta["status"]="provisional_pass" if features else "no_usable_features"
    except Exception as e:
        meta.update(status="review_required",error=str(e))
    finally:
        meta["qc"]=qc
        outcome.write_text(json.dumps(meta,ensure_ascii=False),encoding="utf-8")


def main():
    (OUT/"records").mkdir(parents=True,exist_ok=True)
    rows=inventory()
    if "--inventory" in sys.argv:return
    if "--sept" in sys.argv:rows=[r for r in rows if r["batch"]=="9.21"]
    with ProcessPoolExecutor(max_workers=2 if "--sept" in sys.argv else 4) as pool:
        list(pool.map(extract_record,rows))


if __name__=="__main__":main()
