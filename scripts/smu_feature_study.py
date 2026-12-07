"""Read-only, file-level feature study of irregular single-channel current traces.

Run: python -X utf8 scripts/smu_feature_study.py
The old tank and new battery cohorts remain separate throughout.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd
from scipy import signal, stats
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from analyze_202611_tank_e import smu_trace
from shape_plots import plt

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "analysis/smu_comprehensive_20261124"
OLD = Path("D:/Lab/raw/水下信号探测/水桶单通道测试数据")
NEW = Path("E:/水下信号探测/海试样件")
RNG_SEED = 241124
WIDTHS = (.1, .2, .5, 1.)


def robust_sd(x):
    return float(1.4826 * np.median(abs(x - np.median(x))))


def correlation(x, y):
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3 or np.std(x[ok]) < 1e-12 or np.std(y[ok]) < 1e-12:
        return np.nan
    return float(np.corrcoef(x[ok], y[ok])[0, 1])


def time_bins(t, x, width=.1, end=None):
    """True-time bins, no interpolation, gaps stay gaps; at least 3 readings."""
    end = t[-1] if end is None else min(end, t[-1])
    edges = np.arange(int(np.floor((end + 1e-9) / width)) + 1) * width
    ix = np.searchsorted(t, edges, side="left")
    count = np.diff(ix)
    mean = np.full(len(count), np.nan)
    sd = mean.copy()
    for j, (a, b) in enumerate(zip(ix[:-1], ix[1:])):
        if b - a >= 3:
            mean[j] = x[a:b].mean()
            sd[j] = x[a:b].std()
    return edges[:-1] + width / 2, mean, sd, count


def max_run(x):
    edges = np.r_[0, np.flatnonzero(x[1:] != x[:-1]) + 1, len(x)]
    return int(np.diff(edges).max())


def read_record(path):
    before = path.stat()
    t, x, blank = smu_trace(path)
    d = pd.read_csv(path, encoding="utf-8-sig")
    use = ~d[["CH1 Current", "CH1 Time"]].isna().all(axis=1)
    d = d.loc[use]
    point = pd.to_numeric(d.Point, errors="raise").to_numpy()
    repeat = pd.to_numeric(d.Repeat, errors="raise").to_numpy()
    within = np.diff(repeat)==0
    block_starts = np.flatnonzero(~within)+1
    v = (pd.to_numeric(d["CH1 Voltage"], errors="raise").to_numpy()
         if "CH1 Voltage" in d else np.full(len(t), np.nan))
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f"File changed during read: {path}")
    qc = dict(bytes=before.st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
              samples=len(t), export_blank_rows=blank, duration_s=t[-1]-t[0],
              monotonic_time=bool(np.all(np.diff(t)>0)),
              sequential_point_within_repeat=bool(np.all(np.diff(point)[within]==1)),
              repeat_count=len(np.unique(repeat)),
              repeat_start_point_one=bool(np.all(point[block_starts]==1)),
              longest_equal_current_points=max_run(x),
              dt_median_ms=float(np.median(np.diff(t))*1000),
              dt_max_ms=float(np.max(np.diff(t))*1000),
              gaps_gt_50ms=int(np.sum(np.diff(t)>.05)),
              voltage_present=bool(np.isfinite(v).all()),
              voltage_median_v=float(np.median(v)) if np.isfinite(v).all() else np.nan)
    return t-t[0], x, v, qc


def metadata(path, root):
    rel = path.relative_to(root).as_posix()
    seq = re.search(r"(\d+)(?:-\d+)?$", path.stem)
    seq = int(seq[1]) if seq else 0
    if root == OLD:
        condition = rel.split("/")[0]
        kv = re.search(r"(\d+)\s*kv", path.name, re.I)
        distance = re.search(r"/(\d+(?:\.\d+)?)m/", "/"+rel)
        volts = float(kv[1]) * 1000 if kv else 0.
        group = (condition+"/"+str(float(distance[1]))+"m/"+str(int(volts/1000))+"kV"
                 if distance else path.parent.relative_to(root).as_posix())
        return dict(cohort="tank", path=rel, source=str(path), group=group,
                    condition=condition, distance_m=float(distance[1]) if distance else np.nan,
                    excitation_v=volts, repeat=seq, is_blank=condition=="空桶",
                    regular_trial=volts!=20000, detector="TC1")
    setting = path.parent.name
    volts = float(setting[:-1]) if re.fullmatch(r"\d+(?:\.\d+)?V", setting) else np.nan
    return dict(cohort="battery", path=rel, source=str(path), group="海试/"+setting,
                condition="5s_on_5s_off", distance_m=1.63, excitation_v=volts,
                repeat=seq, is_blank=False, regular_trial=True,
                detector="TC1_single_channel_per_operator")


def harmonic_fit(t, x, frequency=50., calibration_s=1.):
    h = np.column_stack([np.ones(len(t)),np.sin(2*np.pi*frequency*t),
                         np.cos(2*np.pi*frequency*t)])
    base = t < calibration_s
    beta = np.linalg.lstsq(h[base],x[base],rcond=None)[0]
    return x-h@beta, float(np.hypot(*beta[1:])), beta


def local_filters(t, x, width):
    """Past/now Haar step and centered dip; centered dip is retrospective."""
    centers = np.arange(1+width, max(1+width, t[-1]-width), .1)
    prefixes = np.r_[0., np.cumsum(x)]
    edges = centers[:,None] + np.array([-1.5,-.5,.5,1.5])*width
    ids = np.searchsorted(t, edges)
    counts = np.diff(ids,axis=1)
    sums = np.diff(prefixes[ids],axis=1)
    means = np.divide(sums,counts,out=np.full_like(sums,np.nan),where=counts>=3)
    dip = .5*(means[:,0]+means[:,2])-means[:,1]
    step = means[:,0]-means[:,1]
    return centers, dip, step


def permutation_entropy(y):
    if len(y)<5:
        return np.nan
    triplets=np.lib.stride_tricks.sliding_window_view(y,3)
    triplets=triplets[np.isfinite(triplets).all(axis=1)]
    if len(triplets)<3: return np.nan
    patterns=np.argsort(triplets,axis=1)
    _, counts=np.unique(patterns,axis=0,return_counts=True)
    return float(stats.entropy(counts)/np.log(6))


def features(t, x, v, horizon):
    use=t<horizon
    t,x,v=t[use],x[use],v[use]
    base=t<1
    location=np.median(x[base])
    sigma=robust_sd(x[base])
    y=x-location
    post=t>=1
    residual,amp50,_=harmonic_fit(t,x)
    f=dict(horizon_s=horizon, base_median_na=location, base_sd_na=sigma,
           M_na=x.mean(), A_na=x.std(), negative_na=-y[post].min(),
           positive_na=y[post].max(), raw_skew=stats.skew(x),
           excess_kurtosis=stats.kurtosis(x), quantile_span_na=np.quantile(x,.95)-np.quantile(x,.05),
           late_shift_na=np.median(x[t>=horizon-1])-location,
           negative_sigma=-y[post].min()/sigma, amp50_na=amp50,
           r50_base_sd_na=robust_sd(residual[base]),
           r50_negative_na=-residual[post].min(),
           raw_current_voltage_corr=correlation(x,v),
           base_current_voltage_corr=correlation(x[base],v[base]))
    # Spectral fractions are LS-score integrals, not calibrated PSD band powers.
    frequencies=np.arange(.2,100.0001,.05)
    centered=x-np.column_stack([np.ones(len(t)),t])@np.linalg.lstsq(
        np.column_stack([np.ones(len(t)),t]),x,rcond=None)[0]
    power=signal.lombscargle(t,centered,2*np.pi*frequencies,normalize=True,floating_mean=True)
    peak=int(np.argmax(power))
    f.update(ls_peak_hz=frequencies[peak],ls_peak_score=power[peak])
    total=power[frequencies<30].sum()
    for lo,hi in ((.2,1),(1,5),(5,15),(15,30)):
        f[f"ls_fraction_{lo}_{hi}"]=float(power[(frequencies>=lo)&(frequencies<hi)].sum()/total)
    for prefix,z in (("raw",y),("r50",residual)):
        for width in WIDTHS:
            key=f"{prefix}_{int(width*1000)}ms"
            bt,bm,bs,_=time_bins(t,z,width)
            valid=(bt>=1)&np.isfinite(bm)
            bvalid=(bt<1)&np.isfinite(bm)
            f[key+"_negative_na"]=-float(np.min(bm[valid]))
            f[key+"_positive_na"]=float(np.max(bm[valid]))
            f[key+"_rms_max_na"]=float(np.max(bs[valid]))
            f[key+"_rms_median_na"]=float(np.median(bs[valid]))
            f[key+"_rms_sd_na"]=float(np.std(bs[valid],ddof=1))
            f[key+"_rms_ratio"]=float(np.max(bs[valid])/max(np.median(bs[bvalid]),1e-12))
            ct,dip,step=local_filters(t,z,width)
            ok=np.isfinite(dip)
            f[key+"_dip_na"]=float(np.max(dip[ok])) if ok.any() else np.nan
            f[key+"_step_na"]=float(np.nanmax(abs(step))) if np.isfinite(step).any() else np.nan
            if prefix=="raw":
                f[key+"_dip_sigma"]=f[key+"_dip_na"]/sigma
            if width==.1:
                pairs=np.isfinite(bm[1:])&np.isfinite(bm[:-1])
                f[prefix+"_acf_100ms"]=correlation(bm[:-1][pairs],bm[1:][pairs])
                f[prefix+"_mean_std_na"]=float(np.nanstd(bm))
                f[prefix+"_entropy"]=permutation_entropy(bm)
                f[prefix+"_rms_W_na"]=float(np.nanstd(bs,ddof=1))
                f[prefix+"_coverage"]=float(np.isfinite(bm).mean())
    return f,frequencies,power


def sixplot(t,x,label,out):
    b,m,r,_=time_bins(t,x,.1)
    m=m-np.median(x[t<1]); good=np.isfinite(m)
    fig,ax=plt.subplots(1,6,figsize=(19,3),layout="constrained")
    ax[0].scatter(t,x-np.median(x[t<1]),s=1,alpha=.25,color="#477d8d")
    ax[0].plot(b,m,lw=.7,color="#0c6771")
    ax[0].set(title="顺序图",xlabel="时间 / s",ylabel="电流偏移 / nA")
    pair=good[:-1]&good[1:]
    ax[1].scatter(m[:-1][pair],m[1:][pair],s=6)
    ax[1].set(title="滞后图",xlabel="前窗 / nA",ylabel="后窗 / nA")
    ax[2].hist(m[good],bins="auto")
    ax[2].set(title="直方图",xlabel="窗均值偏移 / nA",ylabel="窗数")
    (q,z),(a,c,_)=stats.probplot(m[good]); ax[3].scatter(q,z,s=6); ax[3].plot(q,a*q+c)
    ax[3].set(title="正态概率图",xlabel="理论正态分位数",ylabel="窗均值偏移 / nA")
    lag=np.arange(1,min(201,len(m)//2))
    ax[4].plot(lag*.1,[correlation(m[:-i],m[i:]) for i in lag])
    ax[4].set(title="ACF",xlabel="滞后 / s",ylabel="相关系数",ylim=(-1.05,1.05))
    ax[5].plot(b,r,lw=.8); ax[5].set(title="窗内去均值 RMS",xlabel="时间 / s",ylabel="nA",ylim=(0,None))
    fig.suptitle(label+" | 0.1 s 真时间分窗；不足3点留空；所有点保留")
    fig.savefig(out,dpi=130); plt.close(fig)


def classification(frame):
    """Whole-file repeats held out; diagnose batch confounding, not deployment."""
    rows,preds=[],[]
    families={
        "baseline_only":["base_median_na","base_sd_na","amp50_na"],
        "raw_dip":["raw_100ms_dip_sigma","raw_200ms_dip_sigma","negative_sigma"],
        "local_shape":["raw_100ms_dip_sigma","raw_200ms_dip_sigma","raw_acf_100ms","raw_skew"],
        "rms":["raw_100ms_rms_ratio","raw_200ms_rms_ratio","raw_500ms_rms_ratio"],
        "spectrum":["ls_fraction_0.2_1","ls_fraction_1_5","ls_fraction_5_15","ls_fraction_15_30"],
        "r50_dip":["r50_100ms_dip_na","r50_200ms_dip_na","r50_100ms_negative_na"],
    }
    old=frame[(frame.cohort=="tank")&frame.regular_trial]
    for label,positive,negative,horizon in (
        ("salt_vs_north_blank",old.condition.eq("盐水+信号源"),old.group.eq("空桶/正北方向"),10.),
        ("fresh_vs_nw_blank",old.condition.eq("注水+信号源"),old.group.eq("空桶/西北方向"),5.),
        ("salt_vs_all_blank",old.condition.eq("盐水+信号源"),old.is_blank,10.),
    ):
        d=old[(positive|negative)&old.horizon_s.eq(horizon)].copy()
        y=(~d.is_blank).astype(int).to_numpy()
        folds=(d.repeat.to_numpy()-1)%5
        for family,cols in families.items():
            proba=np.full(len(d),np.nan)
            for fold in range(5):
                test=folds==fold
                model=make_pipeline(StandardScaler(),LogisticRegression(C=.1,class_weight="balanced",max_iter=2000))
                model.fit(d.loc[~test,cols],y[~test])
                proba[test]=model.predict_proba(d.loc[test,cols])[:,1]
            yp=(proba>=.5).astype(int)
            tn,fp,fn,tp=confusion_matrix(y,yp,labels=[0,1]).ravel()
            rows.append(dict(comparison=label,family=family,n=len(d),TP=tp,FN=fn,TN=tn,FP=fp,
                             BA=balanced_accuracy_score(y,yp),AUC=roc_auc_score(y,proba)))
            preds.extend(dict(comparison=label,family=family,path=p,truth=int(yy),probability=float(pr))
                         for p,yy,pr in zip(d.path,y,proba))
    pd.DataFrame(rows).to_csv(OUT/"classification_diagnostics.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(preds).to_csv(OUT/"classification_predictions.csv",index=False,encoding="utf-8-sig")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-gallery",action="store_true")
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/"sixplots").mkdir(exist_ok=True)
    (OUT/"traces").mkdir(exist_ok=True)
    records,feature_rows,errors=[],[],[]
    spectra={}
    for root in (OLD,NEW):
        for path in sorted(root.rglob("*.csv")):
            if root==NEW and "单通道" not in path.parts:
                continue
            meta=metadata(path,root)
            tag=hashlib.sha256(str(path).encode()).hexdigest()[:12]
            try:
                t,x,v,qc=read_record(path)
            except (ValueError,OSError,KeyError) as exc:
                errors.append(dict(source=str(path),error=str(exc))); continue
            key=meta|dict(tag=tag)
            records.append(key|qc)
            np.savez_compressed(OUT/"traces"/f"{tag}.npz",t=t,current_na=x,voltage_v=v)
            horizons=(5.,10.) if t[-1]>=10 else (5.,) if t[-1]>=5 else ()
            for horizon in horizons:
                ff,f,p=features(t,x,v,horizon)
                feature_rows.append(key|ff)
                spectra[tag+"_"+str(int(horizon))]=p
            if not args.no_gallery:
                sixplot(t,x,meta["group"]+" / "+path.stem,OUT/"sixplots"/f"{tag}.png")
            if len(records)%20==0:
                print("SMU files",len(records),flush=True)
    inv=pd.DataFrame(records)
    inv.to_csv(OUT/"inventory_qc.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(errors,columns=["source","error"]).to_csv(OUT/"read_errors.csv",index=False,encoding="utf-8-sig")
    frame=pd.DataFrame(feature_rows)
    frame.to_csv(OUT/"features.csv",index=False,encoding="utf-8-sig")
    np.savez_compressed(OUT/"spectra.npz",frequency_hz=f,**spectra)
    classification(frame)
    config=dict(date="2026-11-24",seed=RNG_SEED,widths_s=WIDTHS,units="nA",
                raw_roots=[str(OLD),str(NEW)],known_protocol={"battery":"5s on / 5s off; phase unspecified"},
                assumptions=["first second is a candidate reference, not synchronized OFF truth",
                             "CSV voltage is readback, not proof of programmed bias settings",
                             "no automatic blank sharing across water, distance, bias or date"],
                note="Exploratory historical validation, not a blind independent experiment")
    (OUT/"config.json").write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding="utf-8")
    print(inv.groupby("group").agg(n=("source","size"),duration=("duration_s","median"),voltage=("voltage_median_v","median")).to_string())
    print("Errors",len(errors),"features",len(frame),flush=True)


if __name__=="__main__":
    main()
