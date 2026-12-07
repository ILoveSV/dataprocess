"""Overlay two battery states using phase bins of unfiltered CH6 samples."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from audit_intrinsic_waveform_fingerprint import center_frequency
from inspect_raw_excursions import FS, ROOT, channels, segment


def zoom(root, ch):
    fig,axs=plt.subplots(1,2,figsize=(8.7,3.7),sharex=True,sharey=True,layout="constrained")
    for ax,s,desc,color in zip(axs,(2.,6.),("左圈 · 低平台","右圈 · 高平台"),("#236387","#bd5228")):
        x=segment(ch,s-.05,s+.05)
        t=np.arange(len(x))/FS
        f=center_frequency(x,5718)
        z=np.sum((x-x.mean())*np.hanning(len(x))*np.exp(-2j*np.pi*f*t))
        cycles=f*t+np.angle(z)/(2*np.pi)
        start=(np.ceil(f*.05+np.angle(z)/(2*np.pi))-np.angle(z)/(2*np.pi))/f
        ix=(t>=start)&(t<start+1/f)
        ax.plot((t[ix]-start)*1e6,(x[ix]-x.mean())*1e3,".-",color=color,ms=3,lw=1)
        ax.set(title=f"{desc}（约 {s:g} s）",xlabel="周期内时间 (µs)",xlim=(0,176))
        ax.grid(alpha=.18)
    axs[0].set_ylabel("原始电压减局部均值 (mV)")
    fig.savefig(root/"ch6_red_circles_single_cycle.png",dpi=175)


def main():
    file, = Path("D:/Lab/raw").rglob("20261120152806*.tdms")
    edges = pd.read_csv(ROOT/"analysis/battery_20261120/ch8_edges.csv")
    edges = edges[(edges.tag == 152806) & (edges.time_s < 31)]
    t = np.arange(FS//10)/FS
    taper = np.hanning(len(t))
    bins = 72
    curves = {False: [], True: []}
    plt.rcParams.update({"font.family": "Microsoft YaHei","axes.unicode_minus": False})
    root=ROOT/"analysis/battery_narrowband_realtime_report_20261126"
    with channels(file) as ch:
        zoom(root,ch[5])
        for r in edges.itertuples():
            platform = segment(ch[5],r.time_s+1,r.time_s+3)
            dc = platform.mean()
            blocks = []
            for x in platform.reshape(-1,len(t)):
                f = center_frequency(x,5718)
                z = np.sum((x-x.mean())*taper*np.exp(-2j*np.pi*f*t))
                phase = (f*t+np.angle(z)/(2*np.pi))%1
                idx = (phase*bins).astype(int)
                blocks.append(np.bincount(idx,weights=x-dc,minlength=bins) /
                              np.bincount(idx,minlength=bins))
            curves[r.delta_mv < 0].append(np.mean(blocks,axis=0))
    plt.rcParams.update({"font.family": "Microsoft YaHei","axes.unicode_minus": False})
    fig,ax=plt.subplots(figsize=(8.1,4.3),layout="constrained")
    phase=(np.arange(bins)+.5)/bins
    ax.plot(phase,np.mean(curves[False],axis=0)*1e3,label="未开启激励",color="#236387",lw=2.4)
    ax.plot(phase,np.mean(curves[True],axis=0)*1e3,label="开启激励",color="#bd5228",
            lw=1.5,ls="--")
    ax.set(xlim=(0,1),xlabel="CH6 本征周期相位",ylabel="相对平台平均电压 (mV)",
           title="TC2 CH6　原始波形按本征周期对齐")
    ax.grid(alpha=.18)
    ax.legend(frameon=False)
    fig.savefig(ROOT/"analysis/battery_narrowband_realtime_report_20261126/ch6_aligned_raw_on_off.png",dpi=175)


if __name__ == "__main__":
    main()
