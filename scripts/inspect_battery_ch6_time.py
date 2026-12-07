"""Show where the battery CH6 narrowband contrast sits in raw time."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.signal import butter, sosfiltfilt, welch

from audit_intrinsic_waveform_fingerprint import center_frequency, coefficients
from inspect_raw_excursions import ROOT, FS, channels, segment


def aligned(root, x, nb, edges):
    phase = np.arange(256)/256
    orders = np.arange(1,17)
    basis = np.exp(2j*np.pi*phase[:,None]*orders)
    time = np.arange(FS//10)/FS
    curves, powers = [], []
    for r in edges.itertuples():
        cs, ps = [], []
        for s in r.time_s+1+np.arange(20)*.1:
            i = round(s*FS)
            y = x[i:i+len(time)]
            f = center_frequency(y,5718)
            c = coefficients(y,f)
            cs.append(c)
            z = np.sum((y-y.mean())*np.hanning(len(y))*np.exp(-2j*np.pi*f*time))
            phi = (f*time+np.angle(z)/(2*np.pi))%1
            g = (32*phi).astype(int)
            ps.append(np.bincount(g,weights=nb[i:i+len(y)]**2,minlength=32) /
                      np.bincount(g,minlength=32))
        curves.append(np.real(basis@np.mean(cs,axis=0)))
        powers.append(np.mean(ps,axis=0))
    curves = np.array(curves)
    powers = np.array(powers)
    high,low = curves[::2],curves[1::2]
    dif = (high-low)*1e6
    print("Aligned high-low waveform RMS uV by cycle pair:", np.sqrt(np.mean(dif**2,axis=1)))
    print("Aligned same-state pair RMS uV:",
          np.sqrt(np.mean(np.diff(high,axis=0)**2,axis=1))*1e6,
          np.sqrt(np.mean(np.diff(low,axis=0)**2,axis=1))*1e6)
    print("Median high-low curve peak abs uV:", np.max(abs(np.median(dif,axis=0))))
    for h,l,d in zip(high,low,dif):
        ref = (h+l)/2
        slope = (np.roll(ref,-1)-np.roll(ref,1))*128
        gain,shift = np.linalg.lstsq(np.column_stack((ref,slope))*1e6,d,rcond=None)[0]
        err = d-(gain*ref+shift*slope)*1e6
        print("gain pct, shift ns, remaining RMS uV:",100*gain,shift/5718*1e9,np.std(err))
    fig,ax=plt.subplots(1,3,figsize=(12.4,3.65),layout="constrained")
    for name,a in [("High",high),("Low",low)]:
        ax[0].plot(phase,np.mean(a,axis=0)*1e3,label=name)
    for i,d in enumerate(dif,1):
        ax[1].plot(phase,d,label=f"Pair {i}",alpha=.75)
    ax[1].plot(phase,np.median(dif,axis=0),color="black",lw=1.25,label="Median")
    for name,p in [("High",powers[::2]),("Low",powers[1::2])]:
        a=np.sqrt(p)*1e6
        u=(np.arange(32)+.5)/32
        ax[2].plot(u,a.mean(axis=0),label=name)
        ax[2].fill_between(u,a.min(axis=0),a.max(axis=0),alpha=.15)
        print(name,"mean phase-band RMS uV range",a.mean(axis=0).min(),a.mean(axis=0).max())
    for a,title,y in zip(ax,["Aligned intrinsic waveform","High minus low","Band RMS by intrinsic phase"],
                         ["Voltage (mV)","Voltage difference (uV)","42.23 kHz band RMS (uV)"]):
        a.set(xlabel="Intrinsic cycle phase (cycles)",ylabel=y,title=title)
        a.legend(fontsize=8)
    fig.savefig(root/"ch6_aligned_cycle.png",dpi=155)


def main():
    root = ROOT/"analysis/battery_narrowband_realtime_report_20261126"
    file, = Path("D:/Lab/raw").rglob("20261120152806*.tdms")
    with channels(file) as ch:
        x = segment(ch[5],0,33)
    sos = butter(3,[42200,42260],fs=FS,btype="bandpass",output="sos")
    nb = sosfiltfilt(sos,x-x.mean())
    blocks = x.reshape(-1,FS//10)
    times = np.arange(1,len(blocks)+1)*.1
    f,p = welch(blocks,fs=FS,nperseg=FS//10)
    pband = p[:,(f>=42200)&(f<=42260)].sum(axis=1)*10
    narrow = np.sqrt(pband.reshape(-1,2).mean(axis=1))*1e6
    edges = pd.read_csv(ROOT/"analysis/battery_20261120/ch8_edges.csv")
    edges = edges[(edges.tag==152806)&(edges.time_s<31)]
    fig,ax=plt.subplots(2,2,figsize=(12,6.8),layout="constrained")
    ax[0,0].plot(times,(blocks.mean(axis=1)-np.median(blocks.mean(axis=1)))*1e6,label="0.1 s mean")
    ax[0,0].set(ylabel="Raw mean minus median (uV)",title="CH6 raw time-domain level")
    ax[1,0].plot(times[1::2],narrow,color="#a54824")
    ax[1,0].set(xlabel="Record time (s)",ylabel="Band RMS (uV)",title="42.20–42.26 kHz, 0.2 s RMS")
    for a in ax[:,0]:
        for r in edges.itertuples():
            a.axvline(r.time_s,color="#364d5c",alpha=.5,lw=.7,ls="--" if r.delta_mv<0 else ":")
    for s,color in [(6.,"#a54824"),(11.,"#225f85")]:
        k=round(s*FS)
        sl=slice(k,k+round(.001*FS))
        t=np.arange(round(.001*FS))/FS*1e3
        ax[0,1].plot(t,(x[sl]-np.mean(x[k:k+FS//10]))*1e3,color=color,alpha=.83,label=f"{s:g} s")
        ax[1,1].plot(t,nb[sl]*1e6,color=color,label=f"{s:g} s")
    ax[0,1].set(ylabel="Raw AC (mV)",title="1 ms raw slices (no phase alignment)")
    ax[1,1].set(xlabel="Time within slice (ms)",ylabel="Band component (uV)",
                title="Same slices, band-pass for visualization only")
    for a in ax[:,1]:
        a.legend()
    fig.savefig(root/"ch6_raw_vs_narrowband_time.png",dpi=155)
    for a,b,label in [(5.5,8.5,"high"),(10.4,13.4,"low")]:
        sel=(times>a)&(times<=b)
        print(label, "raw mean V",np.median(blocks[sel].mean(axis=1)),
              "raw RMS mV",np.median(blocks[sel].std(axis=1))*1e3,
              "narrow RMS uV",np.median(narrow[sel[1::2]]))
    print(edges.to_string(index=False))
    aligned(root,x,nb,edges)


if __name__=="__main__":
    main()
