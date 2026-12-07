"""Audit fixed-band electrochemical candidates against drifting native harmonics."""
import numpy as np
import pandas as pd
from scipy import signal

from narrowband_transfer_electro import DEST,load,templates
from battery_comb_tracking import interpolate


def fold_frequency(f):
    return abs((f+200000)%400000-200000)


def follow_ridge(power,center):
    fixed=power[:,center-3:center+4].sum(1)
    at=int(np.argmax(signal.medfilt(fixed,5)))
    peak=np.zeros(len(power),dtype=int)
    peak[at]=np.argmax(power[at,center-3:center+4])+center-3
    for direction in (1,-1):
        for i in range(at+direction,len(power) if direction>0 else -1,direction):
            prior=peak[i-direction]
            a,b=max(1,prior-6),min(power.shape[1]-2,prior+6)
            peak[i]=np.argmax(power[i,a:b+1])+a
    frequency=interpolate(power,peak)*10
    ix=np.clip(peak[:,None]+np.arange(-3,4),0,power.shape[1]-1)
    bandpower=power[np.arange(len(power))[:,None],ix].sum(1)*10
    return frequency,bandpower


def analyze():
    candidates=pd.read_csv(DEST/"unknown_time_candidates.csv")
    rows=[];offcomb=[];generic=[]
    for case,length in [("3v5ma2min",120),("35ma",60)]:
        t,p,meta=load(case)
        f=np.arange(p.shape[-1])*10.
        all_f=[]
        cache={"t":t}
        for ch in range(12):
            power=p[:,ch]
            lo,hi=400,1000
            anchor=np.argmax(power[:,lo:hi].mean(0))+lo
            k=power[:,anchor-10:anchor+11].argmax(1)+anchor-10
            f1=interpolate(power,k)*10
            all_f.append(f1)
            cache[f"ch{ch+1:02d}_fundamental_hz"]=f1
            subset=candidates[(candidates.case==case)&(candidates.ch==ch+1)]
            for cand in subset.itertuples():
                center=int(cand.center_hz/10)
                fixed=power[:,center-3:center+4].sum(1)
                strongest=int(np.argmax(signal.medfilt(fixed,5)))
                k0=np.argmax(power[strongest,center-3:center+4])+center-3
                measured0=float(interpolate(power[strongest:strongest+1],np.array([k0]))[0]*10)
                orders=np.arange(1,81)
                predicted0=fold_frequency(orders*f1[strongest])
                h=int(orders[np.argmin(abs(predicted0-measured0))])
                mismatch=float(np.min(abs(predicted0-measured0)))
                expected=fold_frequency(h*f1)/10
                positions=np.clip(np.rint(expected).astype(int)[:,None]+np.arange(-2,3),1,power.shape[1]-2)
                local=power[np.arange(len(t))[:,None],positions]
                peak=positions[np.arange(len(t)),local.argmax(1)]
                ridge_f=interpolate(power,peak)*10
                ix=np.clip(peak[:,None]+np.arange(-3,4),0,power.shape[1]-1)
                tracked_power=power[np.arange(len(t))[:,None],ix].sum(1)*10
                regions=[t<cand.inferred_start_s-2,
                         (t>=cand.inferred_start_s+2)&(t<cand.inferred_end_s-2),t>=cand.inferred_end_s+2]
                levels=[np.median(tracked_power[m]) for m in regions]
                drift_span=np.ptp(ridge_f)
                matches=mismatch<10
                rows.append(dict(case=case,ch=ch+1,frequency_hz=cand.center_hz,harmonic=h,
                                 alias_folded=bool(h*np.median(f1)>200000),match_error_hz=mismatch,
                                 selected_correlation=cand.selected_correlation,
                                 fundamental_start_hz=f1[0],fundamental_end_hz=f1[-1],
                                 ridge_span_hz=drift_span,near_native_harmonic=bool(matches),
                                 fixed_on_before_db=cand.delta_on_before_db,fixed_on_after_db=cand.delta_on_after_db,
                                 tracked_on_before_db=10*np.log10(levels[1]/levels[0]),
                                 tracked_on_after_db=10*np.log10(levels[1]/levels[2]),
                                 tracked_rms_cv=np.std(np.sqrt(tracked_power))/np.mean(np.sqrt(tracked_power))))
                cache[f"ch{ch+1:02d}_{int(cand.center_hz)}_ridge_f"]=ridge_f
                cache[f"ch{ch+1:02d}_{int(cand.center_hz)}_ridge_rms"]=np.sqrt(tracked_power)*1e6
            # A fixed frequency is screened separately only if no native harmonic sweeps near it.
            with np.load(DEST/f"{case}_search.npz") as z:
                scores=z[f"ch{ch+1:02d}_score"]
                best=z[f"ch{ch+1:02d}_best"]
                tm=z["templates"]
            clear=(f>=40)&(f<=199000)
            for h in range(1,81):
                ridge=fold_frequency(h*f1)
                clear&=~((f>=ridge.min()-100)&(f<=ridge.max()+100))
            rankscore=np.where(clear,abs(scores),0)
            peaks=signal.find_peaks(rankscore,distance=20)[0]
            for k in sorted(peaks,key=lambda k:rankscore[k],reverse=True)[:5]:
                if not clear[k]:
                    continue
                a,b=tm[best[k]]
                offcomb.append(dict(case=case,ch=ch+1,frequency_hz=f[k],selected_correlation=scores[k],
                                    inferred_start_s=a,inferred_end_s=b))
        cache["fundamental_hz"]=np.column_stack(all_f)
        np.savez_compressed(DEST/f"{case}_drift.npz",**cache)
        # Off-comb candidates can still be moving unrelated lines; follow the observed ridge directly.
        extras=[r for r in offcomb if r["case"]==case]
        extra_cache={"t":t}
        for r in extras:
            ch=r["ch"]-1;k=round(r["frequency_hz"]/10)
            rf,rp=follow_ridge(p[:,ch],k)
            a,b=r["inferred_start_s"],r["inferred_end_s"]
            masks=[t<a-2,(t>=a+2)&(t<b-2),t>=b+2]
            levels=[np.median(rp[m]) for m in masks]
            generic.append(dict(**r,ridge_start_hz=rf[0],ridge_end_hz=rf[-1],ridge_span_hz=np.ptp(rf),
                                tracked_on_before_db=10*np.log10(levels[1]/levels[0]),
                                tracked_on_after_db=10*np.log10(levels[1]/levels[2]),
                                tracked_median_rms_uv=np.sqrt(np.median(rp))*1e6))
            prefix=f"ch{ch+1:02d}_{int(r['frequency_hz'])}"
            extra_cache[prefix+"_frequency"]=rf
            extra_cache[prefix+"_rms"]=np.sqrt(rp)*1e6
        np.savez_compressed(DEST/f"{case}_offcomb_tracks.npz",**extra_cache)
    table=pd.DataFrame(rows)
    table.to_csv(DEST/"drift_audit.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(offcomb).to_csv(DEST/"offcomb_candidates.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(generic).to_csv(DEST/"offcomb_ridge_audit.csv",index=False,encoding="utf-8-sig")
    print(table.groupby("case").head(10).to_string(index=False),flush=True)


if __name__=="__main__":
    analyze()
