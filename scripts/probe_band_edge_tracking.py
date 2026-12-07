"""Compare fixed-band and tracked-line RMS on the 11.12 CH02 pump record."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.fft import rfft
from scipy.signal import find_peaks

from experiments.realtime_response.band_envelope import POWER_SCALE, TAPER
from experiments.realtime_response.replay import Config, windows


BIN_HZ = 10
TRACK_RADIUS_HZ = 30
FIXED = (74500, 74750)


def track(path, seed_hz):
    channels = windows(path, Config())
    next(channels)
    time, estimates, spectra = [], [], []
    low = round((seed_hz - 180) / BIN_HZ)
    high = round((seed_hz + 180) / BIN_HZ)
    previous = seed_hz
    for end, block in channels:
        x = block[1]
        power = abs(rfft((x-x.mean())*TAPER))**2*POWER_SCALE
        fixed = np.sqrt(power[FIXED[0]//BIN_HZ:FIXED[1]//BIN_HZ].sum())*1e6
        candidates = low + find_peaks(power[low:high+1])[0]
        floor = max(1e-30, np.median(power[low:high+1]))
        candidates = candidates[(abs(candidates*BIN_HZ-previous) <= 25) & (power[candidates] >= 100*floor)]
        candidates = candidates[np.argsort(-power[candidates])]
        frequency = rms = np.nan
        if candidates.size and (candidates.size == 1 or power[candidates[0]] >= 2*power[candidates[1]]):
            k = candidates[0]
            left, center, right = np.log(np.maximum(1e-30,power[k-1:k+2]))
            offset = .5*(left-right)/(left-2*center+right)
            frequency = (k+offset)*BIN_HZ
            radius = TRACK_RADIUS_HZ//BIN_HZ
            rms = np.sqrt(power[k-radius:k+radius+1].sum())*1e6
            previous = frequency
        time.append(end)
        estimates.append((frequency, fixed, rms))
        spectra.append(power[7442:7460])
    return np.array(time), np.array(estimates), np.array(spectra)


def plot(out, t, a, spectra):
    plt.rcParams.update({"font.family":"Microsoft YaHei", "axes.unicode_minus":False, "font.size":11})
    fig,axes = plt.subplots(3,1,sharex=True,figsize=(11,7.2),layout="constrained",
                           gridspec_kw={"height_ratios":[1.15,1,.8]})
    fig.suptitle("11 月 12 日 · 3 m 水泵实验 · CH02 追踪 74.5 kHz 谱线",fontsize=16)
    axes[0].pcolormesh(t, np.arange(74420,74600,10)-FIXED[0],
                       np.clip(10*np.log10(np.maximum(spectra.T,1e-30)/spectra.max()),-58,0),
                       shading="nearest",cmap="cividis")
    axes[0].axhline(0,color="#fc8057",ls="--",lw=1.5,label="固定带下限")
    axes[0].plot(t,a[:,0]-FIXED[0],color="white",lw=1.15,label="追踪峰位")
    axes[0].set(ylabel="相对下限 (Hz)",ylim=(-70,60),title="峰位从固定带下边界上方漂到下方")
    axes[0].legend(loc="upper right",ncol=2,fontsize=9,facecolor="#354654",labelcolor="white",framealpha=.9)
    axes[1].plot(t,a[:,1],color="#b24f31",lw=1.05,label="固定带 74.500–74.750 kHz")
    axes[1].plot(t,a[:,2],color="#00786a",lw=1.35,label="以峰为中心，约 ±30 Hz")
    axes[1].set(ylabel="RMS (µV)",ylim=(0,810))
    axes[1].legend(loc="center right",fontsize=9)
    ref=np.nanmedian(a[(t>2)&(t<=15),2])
    axes[2].plot(t,a[:,2]-ref,color="#00786a",lw=1)
    axes[2].axhline(0,color="#74858d",ls="--",lw=1)
    axes[2].set(ylabel="追踪 RMS 差值 (µV)",xlabel="采集时间 (s)",title="放大追踪 RMS：相对 2–15 s 停机段中位数")
    for ax in axes:
        ax.set_xlim(0,t[-1]);ax.spines[["top","right"]].set_visible(False)
        for lo,hi in [(25,35),(50,60),(90,100)]:
            if ax is axes[0]:
                ax.axvline(lo,color="white",alpha=.6,lw=.9)
            else:
                ax.axvspan(lo,hi,color="#cedae2",alpha=.42,zorder=0)
        if ax is not axes[0]:
            ax.grid(axis="y",alpha=.24)
    axes[2].text(.99,.92,"灰带：手操后预留的过渡段",ha="right",va="top",transform=axes[2].transAxes,
                 fontsize=9,color="#4d5d65")
    fig.savefig(out,dpi=160,facecolor="white")
    plt.close(fig)


def main():
    raw=Path("E:/Lab/raw/11.12")
    out=Path(__file__).resolve().parents[1]/"analysis"/"band_edge_tracking_20261206"
    out.mkdir(parents=True,exist_ok=True)
    for file,seed in [("3m1/20261112222044*.tdms",74505),("back3/20261112220828*.tdms",74930)]:
        path,=raw.glob(file)
        t,a,p=track(path,seed)
        print(path.name,"tracked",np.isfinite(a[:,0]).sum(),"of",len(t),flush=True)
        for lo,hi in [(2,15),(15,24),(36,49),(61,89),(101,105),(101,120)]:
            v=a[(t>=lo+.1-1e-7)&(t<=hi+1e-7)]
            q=np.nanquantile(v,[.1,.5,.9],axis=0)
            print(lo,hi,"count",len(v),"median",q[1].round(2),"P90-P10",(q[2]-q[0]).round(2),flush=True)
        if file.startswith("3m1"):
            plot(out/"ch02_fixed_vs_tracked.png",t,a,p)


if __name__=="__main__":
    main()
