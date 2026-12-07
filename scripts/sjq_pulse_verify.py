"""Cross-check periodic residual pulses using local phase templates."""
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import signal

from sjq_signal_audit import RAW, OUT, FS

STEP = FS//20


def residual(x, f, phase):
    j = np.arange(len(phase))
    times = (j+.5)*.001
    base = np.angle(phase*np.exp(-2j*np.pi*f*times))
    offset = np.unwrap(base)
    p = np.polyfit(times,offset,1)
    if np.max(abs(offset-np.polyval(p,times)))>.18:
        return None
    freq=f+p[0]/(2*np.pi)
    frac = np.mod(np.arange(len(x))*(freq/FS),1)*256
    ix = np.floor(frac).astype(int)%256
    counts=np.bincount(ix,minlength=256)
    vals=np.bincount(ix,weights=x-x.mean(),minlength=256)
    good=counts>0
    if good.sum()<220:
        return None
    template=np.interp(np.arange(256),np.flatnonzero(good),vals[good]/counts[good],period=256)
    model=np.interp(frac,np.arange(256)+.5,template,period=256)
    return x-x.mean()-model


def main():
    files=pd.read_csv(OUT/'files.csv')
    rows=[]
    amp=[]
    for file in files.itertuples():
        path,=RAW.rglob(file.file)
        with np.load(OUT/(path.stem+'.npz')) as z:
            ph=z['phase']; freq=np.repeat(z['metrics'][:,:,2],2,axis=0)
        with TdmsFile.open(path) as td:
            group,=td.groups(); channels=group.channels()
            # Reconstruct in contiguous two-second slabs, masking phase-template failures.
            for i in range(0,len(freq),40):
                n=min(40,len(freq)-i)
                raw=np.stack([c[i*STEP:(i+n)*STEP] for c in channels]).reshape(12,n,STEP)
                for j in range(n):
                    k=i+j
                    fits=[residual(raw[c,j],freq[k,c],ph[k*50:(k+1)*50,c]) for c in range(12)]
                    use=[c for c in range(11) if c!=4 and fits[c] is not None]
                    if len(use)<7:
                        continue
                    common=np.median(np.stack([fits[c] for c in use]),axis=0)
                    ids=signal.find_peaks(abs(common),height=.00045,distance=20)[0]
                    counts=np.bincount(ids%100,minlength=100)
                    pooled=sum(np.roll(counts,s) for s in range(-2,3))
                    center=int(pooled.argmax()); near=abs((ids-center+50)%100-50)<=2
                    chosen=ids[near]; count=int(near.sum())
                    positive=ids[common[ids]>0]
                    negative=ids[common[ids]<0]
                    repeated=sum(np.isin(side+100+shift,side).sum()
                                 for side in (positive,negative) for shift in (-1,0,1))
                    rows.append(dict(file=file.file,condition=file.condition,time_s=(k+.5)*.05,
                        usable_channels=len(use),events=len(ids),phase_bin=center,phase_matched=count,
                        phase_fraction=count/max(1,len(ids)),same_sign_period_matches=repeated,
                        fold_common_pp_uv=np.ptp(common.reshape(-1,100).mean(0))*1e6))
                    if count>=30 and count/max(1,len(ids))>=.18:
                        polarity=np.sign(common[chosen])
                        amp.extend(dict(file=file.file,time_s=(k+.5)*.05,ch=c+1,
                             pulse_amp_mv=np.median(fits[c][chosen]*polarity)*1e3)
                             for c in range(12) if fits[c] is not None)
        print(file.file,'done',flush=True)
    pd.DataFrame(rows).to_csv(OUT/'pulse_50ms.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(amp,columns=['file','time_s','ch','pulse_amp_mv']).to_csv(
        OUT/'pulse_channel_amplitudes.csv',index=False,encoding='utf-8-sig')


if __name__=='__main__':main()
