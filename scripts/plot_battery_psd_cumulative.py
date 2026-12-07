"""Cumulative background PSD and a check of fundamental vs tallest peak."""
import csv

import numpy as np
from nptdms import TdmsFile

from battery_comb_tracking import track
from battery_spectral_survey import welch_blocks
from plot_battery_background_raw_scales import SOURCE as LATE_SOURCE
from plot_battery_background_scales import FS, TAGS, read_cache
from plot_battery_three_channel_80s import CHANNELS, COLORS
from plot_battery_three_channel_psd import DEST, db
from shape_plots import plt

BOUNDS=(20_000,80_000)
EXAMPLE_CH=5


def integrated(f,p):
    # The input is on a uniform 1 Hz grid; all positive-frequency bins are included once.
    use=f>0
    total=np.sum(p[use])
    low=np.sum(p[use & (f<BOUNDS[0])])/total
    middle=np.sum(p[(f>=BOUNDS[0])&(f<BOUNDS[1])])/total
    high=np.sum(p[f>=BOUNDS[1]])/total
    np.testing.assert_allclose(low+middle+high,1,rtol=0,atol=1e-12)
    cum=np.r_[0.,np.cumsum(p[use])/total]
    limits=[int(f[np.flatnonzero(cum>=v)[0]]) for v in (.5,.9,.95)]
    return cum,(low,middle,high),limits


def cumulative_plot(f,p):
    fig,(ax,bars)=plt.subplots(1,2,figsize=(15.2,5.8),layout="constrained",gridspec_kw={"width_ratios":[1.6,1]})
    rows=[]
    palette=("#a8c0c8","#146b77","#b46343")
    for i,(ch,c) in enumerate(zip(CHANNELS,COLORS)):
        cum,bands,(f50,f90,f95)=integrated(f,p[:,i])
        ax.plot(f/1000,cum*100,color=c,lw=1.5,label=f"CH{ch} · 90% 到 {f90/1000:.1f} kHz")
        ax.plot(f90/1000,90,"o",ms=5,mfc="white",mec=c,mew=1.4,color=c)
        start=0
        for value,color in zip(bands,palette):
            value*=100
            bars.barh(i,value,left=start,color=color,height=.50)
            bars.text(start+value/2,i,f"{value:.1f}%",ha="center",va="center",
                      color="#122427" if start==0 else "white",fontsize=10)
            start+=value
        rows.append(dict(channel=ch,fraction_lt_20khz=bands[0],
                         fraction_20_to_lt_80khz=bands[1],fraction_80_to_200khz=bands[2],
                         f50_hz=f50,f90_hz=f90,f95_hz=f95))
    ax.axhline(90,color=".5",lw=.8,ls=":")
    for bound in BOUNDS:
        ax.axvline(bound/1000,color=".5",lw=.8,ls="--")
    ax.set(title="从低频累计到当前频率的功率占比",xlabel="频率（kHz）",
           ylabel="累计占比（%）",xlim=(0,200),ylim=(0,103),xticks=[0,20,50,80,110,140,170,200])
    ax.legend(loc="lower right",frameon=False,fontsize=9)
    bars.set(title="三个频段分别占多少",xlabel="占该通道总功率（%）",xlim=(0,100),
             yticks=np.arange(len(CHANNELS)),yticklabels=[f"CH{ch}" for ch in CHANNELS])
    bars.invert_yaxis()
    handles=[plt.Rectangle((0,0),1,1,color=c) for c in palette]
    bars.legend(handles,["<20 kHz","20–<80 kHz","80–200 kHz"],
                loc="upper center",bbox_to_anchor=(.5,-.13),ncol=3,frameon=False,fontsize=8.5)
    fig.suptitle("普通通道背景的累计功率与分带占比\n11 月 20 日 TC2 独立空白 · 同一前 80 s · 每通道非直流总谱功率为 100%",fontsize=16)
    fig.savefig(DEST/"06_cumulative_power_and_bands.png",dpi=170); plt.close(fig)
    with (DEST/"cumulative_power_summary.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def brightest_peak_example(f,old_p):
    meta,*_=read_cache(TAGS[0])
    qc=meta["qc"][EXAMPLE_CH-1]
    assert qc["integrity_ok"] and qc["time_compatible"]
    assert meta["bytes"]==LATE_SOURCE.stat().st_size
    with TdmsFile.open(LATE_SOURCE) as td:
        group,=td.groups(); ch=group.channels()[EXAMPLE_CH-1]
        assert ch.properties["NI_ChannelName"]==qc["channel"] and len(ch)==meta["n"]
        assert str(ch.properties["wf_start_time"])==meta["start"]
        assert np.isclose(ch.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0)
        x=ch[:15*FS]
    assert len(x)==15*FS and np.isfinite(x).all()
    p,_,count,_=welch_blocks(x,1)
    assert count.sum()==29
    _,freqs,_=track(x,8120,[1])
    base0=float(np.median(freqs[:,0]))
    search=np.flatnonzero((f>base0-12)&(f<base0+12))
    base=int(search[np.argmax(p[search])])
    peak=int(np.argmax(p[1:])+1)
    old_peak=int(np.argmax(old_p[1:])+1)
    order=round(peak/base0)
    within_harmonic=abs(peak-order*base0)<max(3,order*float(np.ptp(freqs[:,0])))
    assert peak!=base and order>1 and within_harmonic and peak<65000
    delta=float(db(p[peak])-db(p[base]))
    print(f"11.24 CH{EXAMPLE_CH}: f0={base0:.3f} Hz, fundamental bin={base} Hz, max={peak} Hz, H{order}, delta={delta:.2f} dB")
    with (DEST/"tallest_peak_example.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        row=dict(source=str(LATE_SOURCE),channel=EXAMPLE_CH,start_s=0,end_s=15,welch_windows=int(count.sum()),
                 median_fundamental_hz=base0,fundamental_psd_peak_hz=base,
                 strongest_psd_peak_hz=peak,nearest_harmonic_order=order,strongest_over_fundamental_db=delta)
        w=csv.DictWriter(fp,fieldnames=list(row)); w.writeheader(); w.writerow(row)
    fig,axes=plt.subplots(2,1,figsize=(12.3,6.1),sharex=True,sharey=True,layout="constrained")
    sel=(f>=1)&(f<=65000)
    for ax,z,title,color in zip(axes,(old_p,p),("11.20 独立空白｜前 80 s","11.24 样件空白｜前 15 s"),("#68518a","#146b77")):
        ax.plot(f[sel]/1e3,db(z[sel]),color=color,lw=.78)
        ax.set(title=title,ylabel="PSD（dB）",ylim=(-135,-47),xlim=(0,65))
    for ax,z,k,txt in ((axes[0],old_p,old_peak,f"基频，也是最高峰 · {old_peak/1000:.3f} kHz"),
                       (axes[1],p,base,f"基频 · {base/1000:.3f} kHz"),
                       (axes[1],p,peak,f"最高峰 · {peak/1000:.3f} kHz\n接近第 {order} 阶")):
        right=k/1000>50
        ax.annotate(txt,(k/1000,float(db(z[k]))),xytext=(-10,3) if right else (5,6),
                    textcoords="offset points",ha="right" if right else "left",fontsize=10,
                    va="top" if right else "bottom")
    axes[-1].set_xlabel("频率（kHz）")
    fig.suptitle(f"同为 TC2 CH{EXAMPLE_CH}，最高谱峰不总是基频\n相同的 1 s Hann Welch 口径、1 Hz 栅格；纵轴 dB re 1 V²/Hz",fontsize=15)
    fig.savefig(DEST/"07_fundamental_vs_tallest_peak.png",dpi=170); plt.close(fig)


def main():
    with np.load(DEST/"psd_1hz.npz") as z:
        f,p=z["frequency_hz"],z["psd_v2_per_hz"]
        assert np.array_equal(z["channels"],CHANNELS) and np.array_equal(f,np.arange(FS//2+1))
    cumulative_plot(f,p)
    brightest_peak_example(f,p[:,CHANNELS.index(EXAMPLE_CH)])


if __name__=="__main__":
    main()
