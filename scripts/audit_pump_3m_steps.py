"""Recheck CH03 and CH08 on the TC2 3 m pump record and its matched blank."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import find_peaks

from experiments.realtime_response.replay import windows
from experiments.realtime_response.detector import Config, SpectralChange
from experiments.realtime_response.band_envelope import BandEnvelope, TAPER, POWER_SCALE

ROOT=Path("E:/Lab/raw/11.12")
OUT=Path("tmp/pump_3m_steps.png")
CFG=Config()
NAMES=["42.200–42.260","41.9–42.15","42.31–42.55","10.000–10.250",
       "3.95–4.05","7.95–8.05","11.95–12.05"]
LIMITS=[(42200,42270),(41900,42150),(42310,42550),(10000,10250),
        (3950,4060),(7950,8060),(11950,12060)]

def scan(name,run=False):
    det=SpectralChange(CFG)
    stream=windows(next((ROOT/name).glob("*.tdms")),CFG)
    next(stream)
    rows=[]; co=[]; local=[]; peak=[]; alt=[]; previous=None
    display=BandEnvelope(42200,42260,2500,inclusive=True)
    if run:
        from scipy.signal.windows import blackmanharris
        from scipy.fft import rfft
        bw=blackmanharris(40_000,sym=False)
    for t,x in stream:
        p,_,_=det.features(x)
        bands=np.array([np.sqrt(p[:,lo//10:hi//10].sum(1))*1e6 for lo,hi in LIMITS]).T
        rows.append((t,bands,x.mean(1),np.ptp(x,axis=1),
                     x.std(1),np.max(abs(np.diff(x,axis=1)),axis=1)))
        co.append(p[:,:-1].reshape(12,800,25).sum(2).astype("f"))
        if run:
            display.append(t,x[2],p[2])
            if 14<t<36:
                joined=np.r_[previous,x[2]]
                for i in range(1,5):
                    frame=joined[i*10000:i*10000+40000]
                    frame=frame-frame.mean()
                    k=rfft(frame*bw)
                    alt.append(abs(k[4000:4451])**2*2/(len(bw)*np.dot(bw,bw)))
                    local.append(abs(rfft(frame*TAPER)[4000:4451])**2*POWER_SCALE)
                    peak.append(t-(4-i)*.025)
            previous=x[2].copy()
    return rows,np.array(co),np.array(local),np.array(peak),np.array(alt), np.array(display.slow),np.array(display.fast)

def main():
    rows,co,spec,ts,bh,slow,fast=scan("3m1",True)
    blank,bc,*_=scan("back3")
    t=np.array([r[0] for r in rows]); amps=np.stack([r[1] for r in rows])
    b=np.stack([r[1] for r in blank])
    means,ptp,wide,dx=(np.stack([r[i] for r in rows]) for i in range(2,6))
    flag=amps[:,7,3]>75
    changes=np.where(flag[1:]!=flag[:-1])[0]+1
    print("CH8 raw crossings:",t[changes].tolist())
    sustained=[k for k in changes if t[k]<100 and np.all(flag[k:k+10]==flag[k])]
    edges=t[sustained]
    print("sustained edges:",edges)
    shown=slow[np.argmax(slow[:,1])]; quick=fast[np.argmax(fast[:,1])]
    print("CH03 UI peak slow and fast:",shown,quick)
    e=np.argmin(abs(t-shown[0])); event=(t>=t[e]-.55)&(t<=t[e]+.55)
    print("CH03 peak:",t[e],amps[e,2], "98th elsewhere", np.quantile(amps[~event,2],.98,axis=0))
    d=np.argmin(abs(ts-quick[0])); f=np.arange(40000,44501,10)
    for ti in (d-3,d-1,d,d+1,d+3):
        for name,p in (("hann",spec[ti]),("BH",bh[ti])):
            loc=find_peaks(p)[0]
            strongest=loc[np.argsort(p[loc])[-8:][::-1]]
            a=np.sqrt(p[220:227].sum())*1e6
            print(ts[ti],name,"band",round(a,2),"peaks",list(zip(f[strongest],np.round(np.sqrt(p[strongest])*1e6,1))))
    print("event all channels target, broad ptp dx; same time blank target median")
    print(np.round(np.c_[amps[e,:,0],ptp[e],dx[e],np.median(b[:,:,0],axis=0)],5))
    print("event all-ch 250 Hz bands gain above baseline, median event")
    db=10*np.log10(np.maximum(np.median(co[event],axis=0),1e-30)/np.maximum(np.median(co[~event],axis=0),1e-30))
    for ch,row in enumerate(db):
        k=np.argsort(row)[-6:][::-1]
        print(ch+1,list(zip(k*250,np.round(row[k],1))))
    intervals=[(4,12),(18,31),(38,44),(51,65),(74,85),(98,116)]
    ix=[(t>=a)&(t<=b) for a,b in intervals]
    print("states",intervals)
    print("ch8 bands",np.round([np.median(amps[j,7],axis=0) for j in ix],2),
          "blank",np.round(np.quantile(b[:,7],[.5,.9,.99],axis=0),2))
    print("ch8 mean, wide",[(np.median(means[j,7]),np.median(wide[j,7])) for j in ix])
    print("same 10 kHz all channels, 6 states and blank")
    print(np.round(np.stack([np.median(amps[j,:,3],axis=0) for j in ix]+[np.median(b[:,:,3],axis=0)],axis=1),2))
    meds=np.stack([np.median(co[j],axis=0) for j in ix])
    gains=10*np.log10(np.maximum(meds,1e-30))
    shifts=np.stack([gains[1]-gains[0],gains[1]-gains[2],gains[3]-gains[2],gains[3]-gains[4],gains[3]-gains[5]])
    # A repeatable band should separate both high states from the neighboring low states.
    print("Best repeated high-state band in each channel: Hz, weakest contrast dB, edge changes dB")
    for ch in range(12):
        k=np.argmax(shifts[:,ch].min(0))
        edge=[]
        for tt in edges:
            l=(t>=tt-2)&(t<=tt-.3); r=(t>=tt+.3)&(t<=tt+2)
            edge.append(10*np.log10(np.median(co[r,ch,k])/np.median(co[l,ch,k])))
        print(ch+1,k*250,round(shifts[:,ch,k].min(),2),np.round(edge,2))
    fig,ax=plt.subplots(2,2,figsize=(13,7),layout="constrained")
    ax[0,0].plot(*slow.T,label="42.200–42.260 kHz (display)",lw=1.1)
    ax[0,0].plot(*fast.T,label="42.200–42.260 kHz (25 ms updates)",lw=.7,alpha=.7)
    ax[0,0].set(xlim=(12,30),ylabel="Band RMS (µV)",title="CH03: does only the target band rise?")
    ax[0,0].legend(fontsize=8)
    for j,label in [(d,"At peak"),(max(0,d-80),"2 s earlier")]:
        ax[0,1].plot(f/1000,10*np.log10(np.maximum(spec[j]/10,1e-30)),label=label)
    ax[0,1].axvspan(42.2,42.26,color="#c47435",alpha=.22)
    ax[0,1].set(xlabel="Frequency (kHz)",ylabel="PSD (dB V²/Hz)",title="CH03: local spectrum")
    ax[0,1].legend(fontsize=8)
    ax[1,0].plot(t,amps[:,7,3],label="10.000–10.250 kHz")
    ax[1,0].plot(t,amps[:,7,4],label="3.950–4.050 kHz",alpha=.8)
    ax[1,0].plot(np.array([r[0] for r in blank]),b[:,7,3],label="10 kHz, matched powered-stop",alpha=.65)
    ax[1,0].set(xlabel="Recording time (s)",ylabel="Band RMS (µV)",title="CH08: operating record and stopped control")
    ax[1,0].legend(fontsize=8)
    for ch in range(12):
        if ch!=7: ax[1,1].plot(t,amps[:,ch,3],label=f"CH{ch+1:02}",lw=.7)
    ax[1,1].set(xlabel="Recording time (s)",ylabel="Band RMS (µV)",title="Other channels: same 10 kHz band")
    ax[1,1].legend(fontsize=7,ncols=3)
    for a in ax[1]:
        for tt in edges: a.axvline(tt,color="#9a592e",ls=":",lw=.8)
    for a in ax.flat: a.grid(alpha=.2)
    fig.savefig(OUT,dpi=150)

if __name__=="__main__":
    main()
