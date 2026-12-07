"""Show the same narrow band at two time scales across three battery cycles."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import butter, sosfiltfilt

from inspect_raw_excursions import ROOT, FS, channels, segment


def main():
    path, = Path("D:/Lab/raw").rglob("20261120152806*.tdms")
    with channels(path) as ch:
        x = segment(ch[5],0,33)
    sos = butter(3,[42200,42260],fs=FS,btype="bandpass",output="sos")
    y = sosfiltfilt(sos,x-x.mean())*1e6
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axes = plt.subplots(3,2,figsize=(11,8),sharey=True,layout="constrained")
    for row,(lo,hi) in enumerate([(2.,6.),(11.,16.),(21.,26.)]):
        for col,dt in enumerate([.1,.0005]):
            ax = axes[row,col]
            i = round(dt*FS)
            t = np.arange(-i,i)/FS*1000
            for s,c,label in [(hi,"#aa4324","开启"),(lo,"#216386","未开启")]:
                j = round(s*FS)
                q = y[j-i:j+i]
                ax.plot(t,q,color=c,lw=.8 if col else .48,label=f"{label} · {s:g} s",alpha=.86)
                if col == 0:
                    print(row+1,label, float(np.sqrt(np.mean(q*q))))
            ax.grid(alpha=.16)
            ax.legend(loc="upper right",fontsize=8,framealpha=.94)
            ax.set_title(f"第 {row+1} 轮 · {'200 ms' if col==0 else '中心 1 ms 放大'}",loc="left")
    for ax in axes[:,0]:
        ax.set_ylabel("带通电压 (µV)")
    for ax in axes[-1,:]:
        ax.set_xlabel("相对于各自截取中心的时间 (ms)")
    fig.suptitle("TC2 CH6 · 42.20–42.26 kHz 带通后的时域波形",fontsize=15)
    fig.savefig(ROOT/"analysis/battery_narrowband_realtime_report_20261126/ch6_band_time_three_pairs.png",dpi=160)
    out = ROOT/"analysis/battery_narrowband_realtime_report_20261126"
    for n,start in enumerate((0,10,19),1):
        x14 = y[start*FS:(start+14)*FS].reshape(-1,FS//1000)
        tx = start+(np.arange(len(x14))+.5)/1000
        panel,ax = plt.subplots(figsize=(11,2.65),layout="constrained")
        ax.fill_between(tx,x14.min(axis=1),x14.max(axis=1),color="#216386",alpha=.88,lw=0)
        ax.set(xlim=(start,start+14),ylim=(-35,35),xlabel="记录时间 (s)",
               ylabel="带通电压 (µV)",title=f"TC2 CH6 · 42.20–42.26 kHz · {start}–{start+14} s")
        ax.grid(alpha=.18)
        panel.savefig(out/f"ch6_band_14s_{n}.png",dpi=155)
        plt.close(panel)


if __name__=="__main__":
    main()
