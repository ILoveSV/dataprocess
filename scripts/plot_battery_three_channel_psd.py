"""PSD views for the same TC2 blank and 80 s used in the mean/RMS comparison."""
import csv
import json

import numpy as np
from nptdms import TdmsFile

from battery_spectral_survey import welch_blocks
from plot_battery_three_channel_80s import BATTERY, CHANNELS, COLORS, FS, OUT, SECONDS, SOURCE, TAG
from shape_plots import plt

DEST=OUT/"psd"
DB_LIMIT=(-134,-52)


def read_psd():
    meta=next(row for row in json.loads((BATTERY/"inventory.json").read_text("utf-8")) if row["tag"]==TAG)
    checks=next(row["qc"] for row in json.loads((BATTERY/"ch8_rms_stack/preflight.json").read_text("utf-8"))
                if row["tag"]==TAG)
    spectra={}
    with TdmsFile.open(SOURCE) as td:
        group,=td.groups()
        for number in CHANNELS:
            ch=group.channels()[number-1]
            q=checks[number-1]
            assert q["integrity_ok"] and q["time_compatible"] and not td.file_status.incomplete_final_segment
            assert ch.properties["NI_ChannelName"]==q["channel"] and len(ch)==q["samples"]
            assert str(ch.properties["wf_start_time"])==meta["stamp"]
            assert np.isclose(ch.properties["wf_increment"]*FS,1,atol=0,rtol=1e-9)
            x=ch[:SECONDS*FS]
            assert len(x)==SECONDS*FS and np.isfinite(x).all()
            p,_,counts,_=welch_blocks(x,1)
            assert p.shape==(FS//2+1,) and counts.sum()==159
            assert np.isclose(p[1:].sum(),x.var(),rtol=.006)
            spectra[number]=p
            print(f"CH{number}: {counts.sum()} Welch windows; spectral RMS {np.sqrt(p[1:].sum())*1e3:.5f} mV",flush=True)
    return spectra


def db(p):
    return 10*np.log10(np.maximum(p,1e-30))


def orders(number,p):
    # Bracket each multiple using the previously measured fundamental track.
    with np.load(BATTERY/"comb_tracking/tracks"/f"{TAG}_ch{number:02d}.npz") as z:
        f=z["f"][z["t"]<SECONDS,0]
    f0=float(np.median(f))
    result=[]
    for order in range(1,int((FS/2-500)/f0)+1):
        nominal=order*f0
        lo=int(np.floor(order*f.min()))-4
        hi=int(np.ceil(order*f.max()))+4
        peak=lo+int(np.argmax(p[lo:hi+1]))
        flank=np.r_[p[max(1,lo-120):lo-5],p[hi+6:min(len(p),hi+121)]]
        contrast=float(db(p[peak])-db(np.median(flank)))
        result.append(dict(channel=number,order=order,fundamental_hz=f0,expected_hz=nominal,
                           search_lower_hz=lo,search_upper_hz=hi,peak_hz=peak,
                           peak_psd_db=float(db(p[peak])),contrast_to_local_median_db=contrast,
                           display_candidate=contrast>=10))
    return result


def rows_plot(freq,spectra,title,name,xlim,*,curves=None):
    fig,axes=plt.subplots(3,1,figsize=(13.6,8.5),sharex=True,layout="constrained")
    selection=(freq>=max(xlim[0]*1e3,1))&(freq<=xlim[1]*1e3)
    for ax,ch,c in zip(axes,CHANNELS,COLORS):
        ax.plot(freq[selection]/1000,db(spectra[ch][selection]),color=c,lw=.78)
        ax.set(ylabel=f"CH{ch}\nPSD（dB）",ylim=DB_LIMIT,xlim=xlim)
        if curves is not None:
            for row in curves[ch]:
                f=row["peak_hz"]/1e3
                if xlim[0]<f<xlim[1] and row["display_candidate"] and row["peak_psd_db"]>-92:
                    ax.annotate(f"{row['order']}阶",(f,row["peak_psd_db"]),xytext=(0,5),
                                textcoords="offset points",ha="center",fontsize=9,color=c)
    axes[-1].set_xlabel("频率（kHz）")
    fig.suptitle(title+"\nTC2 同一条独立空白 · 前 80 s · 400 kSa/s · PSD：dB re 1 V²/Hz",fontsize=16)
    fig.savefig(DEST/name,dpi=170)
    plt.close(fig)


def local_fundamental(freq,spectra,peaks):
    fig,axes=plt.subplots(1,3,figsize=(14.7,4.8),sharey=True,layout="constrained")
    for ax,ch,c in zip(axes,CHANNELS,COLORS):
        r=peaks[ch][0]
        f0=r["fundamental_hz"]
        sel=(freq>=f0-50)&(freq<=f0+50)
        ax.plot(freq[sel],db(spectra[ch][sel]),color=c,lw=1.3)
        ax.axvline(r["peak_hz"],color=".5",ls=":",lw=.85)
        ax.set(title=f"CH{ch}｜峰顶 {r['peak_hz']} Hz",xlabel="绝对频率（Hz）",
               xlim=(f0-50,f0+50),ylim=DB_LIMIT)
        ax.ticklabel_format(axis="x",style="plain",useOffset=False)
    axes[0].set_ylabel("PSD（dB re 1 V²/Hz）")
    fig.suptitle("基频局部放大｜各通道各取基频附近同样宽度的 100 Hz",fontsize=16)
    fig.savefig(DEST/"02_fundamentals_zoom.png",dpi=170)
    plt.close(fig)


def nearby_peaks(freq,spectra,peaks):
    fig,ax=plt.subplots(figsize=(10.8,5.8),layout="constrained")
    sel=(freq>=51500)&(freq<=51710)
    for ch,c in zip(CHANNELS,COLORS):
        ax.plot(freq[sel]/1e3,db(spectra[ch][sel]),color=c,lw=1.05,label=f"CH{ch}")
    for ch,order,c,y in ((4,11,COLORS[0],-64),(1,9,COLORS[1],-73)):
        r=peaks[ch][order-1]
        x=r["peak_hz"]/1e3
        ax.annotate(f"CH{ch} 第{order}阶\n{x:.3f} kHz",xy=(x,r["peak_psd_db"]),
                    xytext=(x+(.035 if ch==4 else -.044),y),ha="center",color=c,fontsize=11,
                    arrowprops={"arrowstyle":"-","color":c,"lw":.9})
    ax.set(title="51.6 kHz 附近：绝对频率接近，但谐波阶次不同",xlabel="频率（kHz）",ylabel="PSD（dB re 1 V²/Hz）",
           ylim=DB_LIMIT,xlim=(51.5,51.71))
    ax.legend(loc="lower left",ncol=3,frameon=False)
    fig.savefig(DEST/"04_nearby_high_peaks.png",dpi=170)
    plt.close(fig)


def harmonic_chart(peaks):
    fig,axes=plt.subplots(3,1,figsize=(13.6,8.5),sharex=True,layout="constrained")
    for ax,ch,c in zip(axes,CHANNELS,COLORS):
        table=peaks[ch][:16]
        use=[r for r in table if r["display_candidate"]]
        om=[r["order"] for r in use]; p=[r["peak_psd_db"] for r in use]
        ax.vlines(om,DB_LIMIT[0],p,color=c,lw=1.4)
        ax.scatter(om,p,s=24,color=c,zorder=3)
        ax.set(ylabel=f"CH{ch}\n峰顶 PSD（dB）",ylim=DB_LIMIT,
               title=f"CH{ch}｜基频约 {table[0]['fundamental_hz']/1000:.3f} kHz")
    axes[-1].set(xlabel="谐波阶次 n（约 n × 各通道自身基频）",xticks=np.arange(1,17),xlim=(.6,16.4))
    fig.suptitle("按各自基频排开的谐波梳｜前 16 阶\n"
                 "标记为搜索区内 PSD 峰值，高于局部参照中位数至少 10 dB；空位不代表该阶为零",fontsize=16)
    fig.savefig(DEST/"05_harmonic_order.png",dpi=170)
    plt.close(fig)


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    plt.rcParams.update({"font.size":11,"axes.spines.top":False,"axes.spines.right":False})
    spectra=read_psd()
    freq=np.arange(FS//2+1)
    peaks={ch:orders(ch,p) for ch,p in spectra.items()}
    rows_plot(freq,spectra,"完整单边 PSD｜0–200 kHz（不显示 DC）","01_full_psd.png",(0,200))
    local_fundamental(freq,spectra,peaks)
    rows_plot(freq,spectra,"高频谱线对照｜40–65 kHz，绝对频率同轴","03_high_band_40_to_65khz.png",(40,65),curves=peaks)
    nearby_peaks(freq,spectra,peaks)
    harmonic_chart(peaks)
    raw=np.column_stack([spectra[ch] for ch in CHANNELS])
    np.savez_compressed(DEST/"psd_1hz.npz",frequency_hz=freq,channels=CHANNELS,psd_v2_per_hz=raw)
    with (DEST/"harmonic_candidates.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(peaks[CHANNELS[0]][0])); w.writeheader()
        for channel in CHANNELS:
            w.writerows(peaks[channel])
            p=spectra[channel]; k=int(np.argmax(p[1:])+1)
            print(f"CH{channel}: fundamental peak {peaks[channel][0]['peak_hz']} Hz, strongest fullband peak {k} Hz")
    notes=dict(source=str(SOURCE),channels=CHANNELS,rate=FS,start_s=0,end_s=SECONDS,
               psd="one-sided Hann Welch, 1 s blocks, 50% overlap, per-block mean removal, 159 blocks, 1 Hz bins",
               harmonics="nominal ranges from archived short-window fundamental track multiplied by order, plus 4 Hz guard; screening only; no source attribution")
    (DEST/"provenance.json").write_text(json.dumps(notes,ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__":
    main()
