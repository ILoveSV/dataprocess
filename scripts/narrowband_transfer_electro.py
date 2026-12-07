"""Descriptive ON/OFF box search with unknown event timing, never treated as truth."""
import json

import numpy as np
import pandas as pd
from scipy import ndimage, signal

from narrowband_transfer_extract import ROOT, OUT

DEST=OUT/"electro"


def load(case):
    if case=="back2_archived":
        folder=ROOT/"experiments"/"20261111_pump"/"cache"/"back"
        with np.load(folder/"features.npz") as z:
            p=z["epoch_psd"]
            n=z["epoch_counts"]
            keep=n==5
            # Match 10 Hz grid by integrating nearby one-Hz PSD bins, not taking every tenth bin.
            ps=ndimage.uniform_filter1d(p[keep],size=11,axis=-1,mode="nearest")[:,:,::10]
        t=np.arange(len(ps))*5+2.5
        meta=json.loads((folder/"metadata.json").read_text("utf-8"))
        return t,ps,meta
    folder=DEST/"cache"/case
    with np.load(folder/"spectra.npz") as z:
        p=z["psd"];t=z["time_s"]
    return t,p,json.loads((folder/"metadata.json").read_text("utf-8"))


def templates(t,duration,length):
    designs=[];info=[]
    # Nominal ON duration is given by the operator; event times are NOT known.
    for width in (length-10,length,length+10):
        for start in np.arange(10,duration-width-10,2):
            q=((t>=start)&(t<start+width)).astype(float)
            trend=np.column_stack((np.ones(len(t)),t-t.mean()))
            q=q-trend@np.linalg.lstsq(trend,q,rcond=None)[0]
            q/=np.linalg.norm(q)
            designs.append(q);info.append((float(start),float(start+width)))
    return np.array(designs),info


def analyze():
    summaries=[];found=[];health=[]
    for case,bg,length in [("3v5ma2min","back-to3v5ma",120),("35ma","back2_archived",60)]:
        t,p,meta=load(case)
        tb,pb,bmeta=load(bg)
        f=np.arange(p.shape[-1])*10
        power=ndimage.uniform_filter1d(p,size=7,axis=-1,mode="nearest")*70
        background=ndimage.uniform_filter1d(pb.mean(0),size=7,axis=-1,mode="nearest")*70
        templates_,times=templates(t,meta["duration_s"],length)
        cache={}
        for ch in range(12):
            x=10*np.log10(np.maximum(power[:,ch],1e-30))
            residual=signal.detrend(x,axis=0)
            std=np.sqrt(np.sum(residual**2,axis=0))
            corr=templates_@residual/np.maximum(std,1e-30)
            best=np.argmax(abs(corr),axis=0)
            score=corr[best,np.arange(len(f))]
            contrast=10*np.log10(np.maximum(p[:,ch].mean(0),1e-30)/np.maximum(pb[:,ch].mean(0),1e-30))
            peak=signal.find_peaks(abs(score),distance=20)[0]
            peak=peak[(f[peak]>=40)&(f[peak]<=199000)]
            peak=sorted(peak,key=lambda k:abs(score[k]),reverse=True)[:8]
            for rank,k in enumerate(peak,1):
                a,b=times[best[k]]
                before=(t>=2)&(t<a-2)
                on=(t>=a+2)&(t<b-2)
                after=(t>=b+2)&(t<meta["duration_s"]-2)
                rms=[float(np.sqrt(np.median(power[mask,ch,k]))*1e6) for mask in (before,on,after)]
                means=[float(np.mean(x[mask,k])) for mask in (before,on,after)]
                row=dict(case=case,ch=ch+1,channel_rank=rank,center_hz=f[k],index=k,
                         inferred_start_s=a,inferred_end_s=b,selected_correlation=score[k],
                         before_rms_uv=rms[0],on_rms_uv=rms[1],after_rms_uv=rms[2],
                         delta_on_before_db=means[1]-means[0],delta_on_after_db=means[1]-means[2],
                         before_after_db=means[2]-means[0],external_bg_rms_uv=np.sqrt(background[ch,k])*1e6)
                found.append(row)
            summaries.extend(dict(case=case,ch=ch+1,frequency_hz=f[k],full_record_bg_db=contrast[k])
                             for k in np.argsort(contrast[10:-100])[-12:]+10)
            cache[f"ch{ch+1:02d}_score"]=score
            cache[f"ch{ch+1:02d}_best"]=best
            health.append(dict(case=case,ch=ch+1,mean_v=meta["channel_mean_v"][ch],rms_v=meta["channel_rms_v"][ch]))
        np.savez_compressed(DEST/f"{case}_search.npz",t=t,power=power,frequency_hz=f,templates=np.array(times),
                            background_power=background,**cache)
        print(f"{case}: {len(times)} unknown-time hypotheses explored, descriptive only",flush=True)
    table=pd.DataFrame(found)
    table["absolute_correlation"]=abs(table.selected_correlation)
    table=table.sort_values(["case","absolute_correlation"],ascending=[True,False])
    table.to_csv(DEST/"unknown_time_candidates.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(summaries).to_csv(DEST/"full_record_bg_peaks.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(health).to_csv(DEST/"channel_levels.csv",index=False,encoding="utf-8-sig")
    print(table.groupby("case").head(8).to_string(index=False),flush=True)


if __name__=="__main__":
    analyze()
