"""Local harmonic projection, pulse timing holdout and background-controlled scores."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import signal

from smu_feature_study import OUT, time_bins, robust_sd, correlation, sixplot
from shape_plots import plt


def project_windows(t,x,width=.1,frequency=50.):
    """Causal at the right bin edge; fit DC + known-frequency quadratures per bin."""
    edges=np.arange(int(np.floor((t[-1]+1e-9)/width))+1)*width
    ix=np.searchsorted(t,edges)
    offset=np.full(len(edges)-1,np.nan); amplitude=offset.copy(); residual=offset.copy()
    count=np.diff(ix)
    for k,(a,b) in enumerate(zip(ix[:-1],ix[1:])):
        if b-a<5: continue
        tt=t[a:b]-edges[k]
        h=np.column_stack([np.ones(len(tt)),np.sin(2*np.pi*frequency*tt),np.cos(2*np.pi*frequency*tt)])
        if np.linalg.cond(h)>100: continue
        beta=np.linalg.lstsq(h,x[a:b],rcond=None)[0]
        offset[k]=beta[0]; amplitude[k]=np.hypot(*beta[1:])
        residual[k]=np.sqrt(np.mean((x[a:b]-h@beta)**2))
    return edges[:-1]+width/2,offset,amplitude,residual,count


def scores(bt,loc,amp,noise,end):
    pre=(bt<1); post=(bt>=1)&(bt<end)
    baseline=float(np.nanmedian(loc[pre]))
    sigma=max(robust_sd(loc[pre][np.isfinite(loc[pre])]),1e-12)
    rn=float(np.nanmedian(noise[pre]))
    peak=int(np.nanargmin(np.where(post,loc,np.nan)))
    # Both raw and normalised scores retained to expose denominator sensitivity.
    return dict(end_s=end,local_offset_negative_na=baseline-float(loc[peak]),
        local_offset_positive_na=float(np.nanmax(loc[post])-baseline),
        local_offset_min_time_s=float(bt[peak]),local_offset_base_sd_na=sigma,
        local_offset_negative_z=(baseline-float(loc[peak]))/sigma,
        local_noise_baseline_na=rn,local_noise_max_na=float(np.nanmax(noise[post])),
        local_noise_max_ratio=float(np.nanmax(noise[post])/max(rn,1e-12)),
        local_noise_p90_ratio=float(np.nanquantile(noise[post],.9)/max(rn,1e-12)),
        local_50amp_baseline_na=float(np.nanmedian(amp[pre])),
        local_50amp_p90_ratio=float(np.nanquantile(amp[post],.9)/np.nanmedian(amp[pre])),
        local_negative_asymmetry=(baseline-float(loc[peak]))/max(float(np.nanmax(loc[post])-baseline),1e-12),
        supported_fraction=float(np.mean(np.isfinite(loc[post]))))


def pulse_holdout(bt,loc):
    """First three minima establish phase/period; later minima are held-out candidates.

    The threshold (0.25 nA) is exploratory, fixed across all three long files.
    Does not establish true ON/OFF event sensitivity without external timestamps.
    """
    value=loc.copy()
    value=value-np.nanmedian(value)
    detect=np.where(np.isfinite(value),-value,-np.inf)
    peaks,_=signal.find_peaks(detect,height=.25,distance=30,prominence=.2)
    peaks=peaks[bt[peaks]>1]
    observed=bt[peaks]
    if len(observed)<4:
        return dict(peaks=observed.tolist(),test_predictions=[],matched=0,n_test=0),[]
    train=observed[:3]
    # A missing detected pulse must not be interpreted as a longer physical cycle.
    intervals=np.diff(train)
    multiples=np.maximum(1,np.rint(intervals/10)).astype(int)
    train_cycle=np.r_[0,np.cumsum(multiples)]
    period=float(np.median(intervals/multiples))
    phase=float(np.mean(train-train_cycle*period))
    # Only score predictions with a complete +/-1 s observation interval.
    expected=np.arange(train_cycle[-1]+1,int(np.floor((bt[-1]-1-phase)/period))+1)*period+phase
    matches=[]
    used=set()
    for value in expected:
        j=int(np.argmin(abs(observed-value)))
        hit=abs(observed[j]-value)<=1. and j>=3 and j not in used
        if hit: used.add(j)
        matches.append(dict(predicted_s=float(value),observed_s=float(observed[j]) if hit else np.nan,
                            error_s=float(observed[j]-value) if hit else np.nan,hit=bool(hit)))
    result=dict(peaks=observed.tolist(),train_peaks=train.tolist(),period_from_first3_s=period,
                training_skipped_cycles=int(train_cycle[-1]+1-len(train)),
                test_predictions=expected.tolist(),n_test=len(expected),matched=len(used),
                unmatched_later_peaks=max(0,len(observed)-3-len(used)),
                median_interval_s=float(np.median(np.diff(observed))),
                min_interval_s=float(np.min(np.diff(observed))),max_interval_s=float(np.max(np.diff(observed))))
    return result,matches


def plateau_score(t,noise,end=8.):
    """Known nominal 5 s active interval; search phase and 4-6 s duration.

    Same maximum search applied to historical blanks; no ground-truth event times.
    """
    use=(t<end)&np.isfinite(noise)
    t,r=t[use],noise[use]
    best=None
    for start in np.arange(.7,end-4.5,.1):
        for duration in np.arange(4.,6.01,.2):
            stop=start+duration
            if stop>end-.5: continue
            before=t<start-.2; active=(t>start+.2)&(t<stop-.2); after=t>stop+.2
            if min(before.sum(),after.sum())<3 or active.sum()<15: continue
            off=max(float(np.median(r[before])),float(np.median(r[after])),1e-12)
            on=float(np.median(r[active])); ratio=on/off
            logged=np.log(np.maximum(r,1e-12))
            # Fit both boundaries, rather than maximizing a flat median plateau.
            regions=(t<start,(t>=start)&(t<stop),t>=stop)
            cost=sum(float(np.sum((logged[s]-logged[s].mean())**2)) for s in regions)
            if best is None or cost<best["log_piecewise_sse"]:
                best=dict(plateau_ratio=ratio,onset_candidate_s=float(start),
                          end_candidate_s=float(stop),high_rms_na=on,reference_rms_na=off,
                          log_piecewise_sse=cost)
    return best


def main():
    inv=pd.read_csv(OUT/"inventory_qc.csv")
    (OUT/"local_projection").mkdir(exist_ok=True)
    rows,cycles,matches,plateaus=[],[],[],[]
    battery=[]
    for rec in inv.to_dict("records"):
        with np.load(OUT/"traces"/(rec["tag"]+".npz")) as z: t,x=z["t"],z["current_na"]
        bt,loc,amp,noise,n=project_windows(t,x)
        np.savez_compressed(OUT/"local_projection"/(rec["tag"]+".npz"),t=bt,offset_na=loc,amplitude50_na=amp,residual_rms_na=noise,n=n)
        for end in (5.,10.):
            if t[-1]>=end: rows.append(rec|scores(bt,loc,amp,noise,end))
        for end in (8.,9.,10.):
            if t[-1]>=end:
                score=plateau_score(bt,noise,end=end)
                if score is not None: plateaus.append(rec|dict(horizon_s=end)|score)
        if rec["cohort"]=="battery":
            battery.append((rec,bt,loc,amp,noise))
            if t[-1]>=30:
                result,ms=pulse_holdout(bt,loc)
                cycles.append(rec|result)
                matches.extend(dict(tag=rec["tag"],**m) for m in ms)
    frame=pd.DataFrame(rows)
    frame.to_csv(OUT/"local_projection_features.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(plateaus).to_csv(OUT/"plateau_matched_horizons.csv",index=False,encoding="utf-8-sig")
    (OUT/"battery_pulse_holdout.json").write_text(json.dumps(cycles,ensure_ascii=False,indent=2),encoding="utf-8")
    pd.DataFrame(matches).to_csv(OUT/"battery_pulse_predictions.csv",index=False,encoding="utf-8-sig")
    methods=["local_offset_negative_z","local_noise_max_ratio","local_noise_p90_ratio","local_negative_asymmetry"]
    results=[]
    for end in (5.,10.):
        d=frame[frame.end_s.eq(end)&frame.regular_trial]
        train=d[d.is_blank & d.repeat.le(3)]
        for method in methods:
            threshold=float(train[method].max())
            test=d[~d.is_blank|d.repeat.gt(3)]
            for group,g in test.groupby("group"):
                results.append(dict(end_s=end,method=method,threshold=threshold,group=group,
                                    n=len(g),hits=int((g[method]>threshold).sum()),median=float(g[method].median())))
    pd.DataFrame(results).to_csv(OUT/"local_projection_thresholds.csv",index=False,encoding="utf-8-sig")
    fig,axes=plt.subplots(len(battery),3,figsize=(15,2*len(battery)),layout="constrained")
    for ax,(rec,t,loc,amp,noise) in zip(axes,battery):
        ax[0].plot(t,loc-np.nanmedian(loc[t<1]),lw=.7)
        ax[1].plot(t,noise,lw=.7,color="#a95e36")
        ax[2].plot(t,amp,lw=.7,color="#197e79")
        ax[0].set(ylabel=rec["group"]+" / "+Path(rec["path"]).stem+"\n偏移 / nA")
        for a in ax: a.set(xlabel="采集相对时间 / s")
        ax[1].set(ylabel="残差RMS / nA"); ax[2].set(ylabel="50 Hz幅值 / nA")
    for a,title in zip(axes[0],("局部谐波拟合的慢电平","扣本窗谐波后的波动强度","本窗周期分量的幅值")): a.set_title(title)
    fig.suptitle("海试单通道全部13条：0.1 s局部拟合，不插值；每窗结束即可计算")
    fig.savefig(OUT/"battery_local_projection.png",dpi=120); plt.close(fig)
    for rec,t,loc,amp,noise in battery:
        sixplot(t,loc,rec["group"]+" 局部50 Hz投影后电平",OUT/"local_projection"/(rec["tag"]+"_shape.png")) if np.isfinite(loc).all() else None
    print(pd.DataFrame(cycles)[["path","period_from_first3_s","n_test","matched","unmatched_later_peaks"]].to_string(index=False))


if __name__=="__main__": main()
