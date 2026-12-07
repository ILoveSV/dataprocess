"""Separate periodic background, transient evidence, and file-label recognition."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import optimize, signal, stats
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, balanced_accuracy_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from smu_feature_study import OUT, robust_sd, time_bins, local_filters, correlation, sixplot
from shape_plots import plt


def harmonic_model(t,x):
    """Robust whole-record 50 Hz fit, diagnostic/offline, not causal filtering."""
    tc=t-t.mean()
    def matrix(f):
        return np.column_stack([np.ones(len(t)),tc,np.sin(2*np.pi*f*t),np.cos(2*np.pi*f*t)])
    grid=np.linspace(49.5,50.5,101)
    errors=[]
    for f in grid:
        h=matrix(f); r=x-h@np.linalg.lstsq(h,x,rcond=None)[0]
        errors.append(np.mean(np.sort(r*r)[:int(.9*len(r))]))
    f0=grid[np.argmin(errors)]; h=matrix(f0)
    b0=np.linalg.lstsq(h,x,rcond=None)[0]
    scale=max(robust_sd(x-h@b0),.01)
    fit=optimize.least_squares(lambda b:matrix(b[4])@b[:4]-x,np.r_[b0,f0],
        bounds=([-np.inf]*4+[49.5],[np.inf]*4+[50.5]),loss="soft_l1",f_scale=scale,
        max_nfev=100,xtol=1e-9,ftol=1e-9,gtol=1e-9)
    predicted=matrix(fit.x[4])@fit.x[:4]
    # Remove only the periodic component. Preserve the slow mean/trend signal.
    periodic=predicted-fit.x[0]-fit.x[1]*tc
    residual=x-periodic
    return residual,dict(fitted_hz=float(fit.x[4]),amplitude50_na=float(np.hypot(*fit.x[2:4])),
                         fit_success=bool(fit.success),slow_slope_na_s=float(fit.x[1]),
                         r2_full=float(1-np.var(x-predicted)/np.var(x)))


def transient_metrics(t,x,residual,end):
    take=t<end; t,x,z=t[take],x[take],residual[take]
    base=t<1; loc=np.median(z[base]); s=max(robust_sd(z[base]),1e-12); z=z-loc
    post=t>=1
    out=dict(end_s=end,clean_base_sd_na=s,clean_negative_na=-z[post].min(),
             clean_positive_na=z[post].max(),clean_min_t_s=t[post][np.argmin(z[post])],
             clean_negative_sigma=-z[post].min()/s,
             clean_end_shift_na=float(np.median(z[t>=end-1])),
             raw_peak_ratio=float((np.median(x[base])-x[post].min())/(x[post].max()-np.median(x[base]))))
    for width in (.1,.2,.5,1.):
        key=str(int(width*1000))+"ms"
        bt,m,r,_=time_bins(t,z,width)
        use=(bt>=1)&np.isfinite(m)
        out["clean_"+key+"_negative_na"]=-float(m[use].min())
        out["clean_"+key+"_negative_sigma"]=-float(m[use].min())/s
        out["clean_"+key+"_rms_ratio"]=float(np.nanmax(r[bt>=1])/max(np.nanmedian(r[bt<1]),1e-12))
        ct,dip,step=local_filters(t,z,width)
        out["clean_"+key+"_dip_na"]=float(np.nanmax(dip))
        out["clean_"+key+"_dip_sigma"]=float(np.nanmax(dip))/s
        # Charge proxy: sampled-bin integral, not physical emitted source charge.
        out["clean_"+key+"_negative_area_pC"]=float(-np.minimum(m[use],0).sum()*width*1000)
    return out


def null_thresholds(d):
    blank=d[d.is_blank]
    calibration=blank[blank.repeat<=3]; held=blank[blank.repeat>3]
    methods=["clean_negative_sigma","clean_100ms_negative_sigma","clean_200ms_negative_sigma",
             "clean_100ms_dip_sigma","clean_200ms_dip_sigma","clean_500ms_dip_sigma",
             "clean_100ms_rms_ratio","raw_peak_ratio"]
    rows=[]; decisions=[]
    for method in methods:
        threshold=float(calibration[method].max())
        for name,g in [("calibration_blank",calibration),("heldout_blank",held),
                       *[(name,g) for name,g in d[~d.is_blank].groupby("group")]]:
            hits=int((g[method]>threshold).sum())
            rows.append(dict(group=name,method=method,threshold=threshold,n=len(g),hits=hits,
                             median=float(g[method].median()),end_s=d.end_s.iloc[0]))
        decisions.extend(dict(tag=r.tag,method=method,threshold=threshold,
                              hit=bool(getattr(r,method)>threshold),score=getattr(r,method)) for r in d.itertuples())
    return rows,decisions


def voltage_transfer(d):
    d=d[(d.cohort=="tank")&d.distance_m.isin([.85,1.7])&d.end_s.eq(10)].copy()
    for name in ("clean_negative_na","clean_100ms_dip_na","clean_200ms_dip_na"):
        d[name+"_norm50"]=d[name]/d.amplitude50_na
    families={"baseline_only":["amplitude50_na","clean_base_sd_na"],
              "peak_normalized":["clean_negative_na_norm50"],
              "multiscale_normalized":["clean_negative_na_norm50","clean_100ms_dip_na_norm50","clean_200ms_dip_na_norm50"]}
    results,preds=[],[]
    for train_distance,test_distance in ((.85,1.7),(1.7,.85)):
        train=d[d.distance_m.eq(train_distance)]; test=d[d.distance_m.eq(test_distance)]
        for family,cols in families.items():
            model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=2000))
            model.fit(train[cols],train.excitation_v)
            yp=model.predict(test[cols]); truth=test.excitation_v.to_numpy()
            matrix=confusion_matrix(truth,yp,labels=[5000,10000,15000])
            results.append(dict(train_m=train_distance,test_m=test_distance,family=family,
                                n=len(test),correct=int(np.sum(yp==truth)),BA=balanced_accuracy_score(truth,yp),
                                confusion=matrix.tolist()))
            preds.extend(dict(tag=tag,train_m=train_distance,family=family,truth_v=int(y),prediction_v=int(p))
                         for tag,y,p in zip(test.tag,truth,yp))
    (OUT/"voltage_transfer.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
    pd.DataFrame(preds).to_csv(OUT/"voltage_predictions.csv",index=False,encoding="utf-8-sig")


def periodic_fit(t,x,frequency):
    t=np.asarray(t); x=np.asarray(x); valid=np.isfinite(x); t,x=t[valid],x[valid]
    h0=np.column_stack([np.ones(len(t)),t-t.mean()])
    base=h0@np.linalg.lstsq(h0,x,rcond=None)[0]
    h=np.column_stack([h0,np.sin(2*np.pi*frequency*t),np.cos(2*np.pi*frequency*t)])
    b=np.linalg.lstsq(h,x,rcond=None)[0]
    ss=np.sum((x-base)**2)
    gain=1-np.sum((x-h@b)**2)/ss if ss>0 else np.nan
    return float(np.hypot(b[-2],b[-1])),float(gain),b


def cycle_check(t,x):
    """10 s template, comparison frequencies, and first-half to second-half phase."""
    bt,m,r,_=time_bins(t,x,.1)
    output=[]
    for kind,y in (("mean",m),("rms",r)):
        keep=(bt>=1)&np.isfinite(y); tt,yy=bt[keep],y[keep]
        amp,gain,beta=periodic_fit(tt,yy,.1)
        frequencies=np.arange(.04,.501,.002)
        values=np.array([periodic_fit(tt,yy,f)[1] for f in frequencies])
        peak=frequencies[np.argmax(values)]
        center=(tt[0]+tt[-1])/2; train=tt<center
        if len(tt)<20: continue
        h=np.column_stack([np.ones(len(tt)),tt-center,np.sin(2*np.pi*.1*tt),np.cos(2*np.pi*.1*tt)])
        b=np.linalg.lstsq(h[train],yy[train],rcond=None)[0]
        phase_model=h[~train,2:]@b[2:]
        ytest=signal.detrend(yy[~train])
        corr=correlation(signal.detrend(phase_model),ytest)
        # Each cycle gets its own score using phase learned only in the first half.
        cycle_results=[]
        for j in range(int(tt[-1]//10)):
            sel=(tt>=j*10)&(tt<(j+1)*10)
            if sel.sum()>=50:
                cycle_results.append(correlation(h[sel,2:]@b[2:],signal.detrend(yy[sel])))
        output.append(dict(kind=kind,cycles_observed=(tt[-1]-tt[0])/10,
            amplitude_01_na=amp,explained_fraction_01=gain,best_frequency_hz=peak,
            best_explained_fraction=float(values.max()),held_half_phase_corr=corr,
            cycle_correlations=cycle_results))
    return output


def report_plots(inv,frame):
    for cohort,group in inv.groupby("cohort"):
        unique=list(group.group.unique())
        fig,axes=plt.subplots(len(unique),2,figsize=(13,2.3*len(unique)),squeeze=False,layout="constrained")
        for row,name in zip(axes,unique):
            for rec in group[group.group.eq(name)].itertuples():
                with np.load(OUT/"traces"/(rec.tag+".npz")) as z:
                    t,x=z["t"],z["current_na"]
                with np.load(OUT/"residuals"/(rec.tag+".npz")) as z: clean=z["current_na"]
                for ax,y in zip(row,(x,clean)):
                    bt,m,_,_=time_bins(t,y,.1)
                    ax.plot(bt,m-np.median(y[t<1]),lw=.65,alpha=.65)
            row[0].set(ylabel=name+"\n电流偏移 / nA",xlabel="采集时间 / s")
            row[1].set(xlabel="采集时间 / s",ylabel="电流偏移 / nA")
            for ax in row: ax.axhline(0,color="gray",lw=.6)
        axes[0,0].set_title("原始电流的 0.1 s 均值，全部重复")
        axes[0,1].set_title("仅扣除稳健拟合的约50 Hz项后；未按负峰对齐")
        fig.suptitle("水桶单通道" if cohort=="tank" else "海试样件单通道：5 s通 / 5 s断，开始相位未知")
        fig.savefig(OUT/(cohort+"_all_repeats.png"),dpi=130); plt.close(fig)
    salt=frame[(frame.cohort=="tank")&frame.distance_m.isin([.85,1.7])&frame.end_s.eq(10)]
    fig,axes=plt.subplots(1,3,figsize=(13,4),layout="constrained")
    for dist,color in ((.85,"#137e83"),(1.7,"#aa6549")):
        d=salt[salt.distance_m.eq(dist)]
        for ax,col in zip(axes,("clean_negative_na","clean_100ms_negative_na","amplitude50_na")):
            for kv,g in d.groupby("excitation_v"):
                rng=np.random.default_rng(1); xx=kv/1000+rng.uniform(-.25,.25,len(g))
                ax.scatter(xx,g[col],s=16,alpha=.6,color=color)
            med=d.groupby("excitation_v")[col].median()
            ax.plot(med.index/1000,med.values,"o-",color=color,label=f"{dist} m")
            ax.set(xlabel="名义激励电压 / kV",ylabel="nA",xticks=[5,10,15]); ax.legend()
    for ax,title in zip(axes,("扣周期后单点负峰","扣周期后 0.1 s 负向均值峰","50 Hz 背景正弦幅值")): ax.set_title(title)
    fig.suptitle("每个散点是一条独立文件；两近距组电压读回均约1 V；尚非随机化剂量试验")
    fig.savefig(OUT/"voltage_response_and_background.png",dpi=160); plt.close(fig)


def main():
    (OUT/"residuals").mkdir(exist_ok=True)
    inv=pd.read_csv(OUT/"inventory_qc.csv")
    rows=[]; cycles=[]
    for i,rec in enumerate(inv.to_dict("records"),1):
        with np.load(OUT/"traces"/(rec["tag"]+".npz")) as z: t,x=z["t"],z["current_na"]
        residual,fit=harmonic_model(t,x)
        np.savez_compressed(OUT/"residuals"/(rec["tag"]+".npz"),current_na=residual)
        for end in (5.,10.):
            if t[-1]>=end:
                rows.append(rec|fit|transient_metrics(t,x,residual,end))
        if rec["cohort"]=="battery":
            cycles.extend(rec|fit|c for c in cycle_check(t,residual))
        if i%30==0: print("harmonic diagnostic",i,flush=True)
    frame=pd.DataFrame(rows)
    frame.to_csv(OUT/"response_features.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(cycles).to_csv(OUT/"battery_periodicity.csv",index=False,encoding="utf-8-sig")
    summaries,decisions=[],[]
    for horizon in (5.,10.):
        d=frame[frame.end_s.eq(horizon)&frame.regular_trial&frame.cohort.eq("tank")]
        s,p=null_thresholds(d); summaries.extend(s); decisions.extend(dict(end_s=horizon,**q) for q in p)
    pd.DataFrame(summaries).to_csv(OUT/"background_threshold_screen.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(decisions).to_csv(OUT/"background_threshold_decisions.csv",index=False,encoding="utf-8-sig")
    voltage_transfer(frame)
    report_plots(inv,frame)
    print("Response rows",len(rows),"periodicity rows",len(cycles),flush=True)


if __name__=="__main__": main()
