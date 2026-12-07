"""Unfiltered raw spectral inventory, all channels and all battery records."""
import argparse
from html import escape
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft, signal

from battery_20261120_extract import OUT, FS
from battery_20261120_stack import plt
from battery_20261120_test import sections

DEST=OUT/"spectral_survey"


def thin_peak(f,y,bins=20000):
    """Peak-preserving display only; do not use the envelope for power integration."""
    if len(y)<=bins:
        return f,y
    width=int(np.ceil(len(y)/bins))
    n=len(y)//width*width
    a=y[:n].reshape(-1,width)
    ix=np.arange(len(a))*width+a.argmax(1)
    ix=np.r_[ix,np.arange(n,len(y))]
    return f[ix],y[ix]


def welch_blocks(x,seconds):
    size=round(FS*seconds)
    step=size//2
    win=signal.windows.hann(size,sym=False)
    total=np.zeros(size//2+1)
    epoch=np.zeros((4,size//2+1))
    counts=np.zeros(4,dtype=int)
    peaks=[]
    for start in range(0,len(x)-size+1,step):
        block=x[start:start+size]
        y=abs(fft.rfft((block-block.mean())*win,workers=2))**2/(FS*np.dot(win,win))
        y[1:-1]*=2
        total+=y
        i=min(3,int(4*(start+size/2)/len(x)))
        epoch[i]+=y
        counts[i]+=1
        if seconds==1:
            peaks.append(np.argmax(y[1:])+1)
    return total/counts.sum(),epoch/np.maximum(counts[:,None],1),counts,np.array(peaks)


def channel_spectrum(x):
    n=len(x)
    dc=float(x.mean())
    sd=float(x.std())
    y=x-dc
    win=signal.windows.hann(n,sym=False)
    nfft=fft.next_fast_len(n)
    amplitude=abs(fft.rfft(y*win,n=nfft,workers=2))*2/win.sum()
    amplitude[0]/=2
    if nfft%2==0:
        amplitude[-1]/=2
    freq=fft.rfftfreq(nfft,1/FS)
    low=freq<=100
    ff,aa=thin_peak(freq[1:],amplitude[1:])
    low_f,low_a=freq[low],amplitude[low]
    del y,win,amplitude,freq
    psd,epochs,counts,peaks=welch_blocks(x,1)
    lp,_,_,_=welch_blocks(x,8)
    lf=fft.rfftfreq(round(8*FS),1/FS)
    return dict(dc=dc,raw_sd=sd,fft_f=ff,fft_amp=aa,fft_low_f=low_f,fft_low_amp=low_a,
                psd=psd,epochs=epochs,epoch_counts=counts,dominant_track=peaks,
                low_psd_f=lf[lf<=100],low_psd=lp[lf<=100],samples=n,nfft=nfft)


def extract():
    rows=json.loads((OUT/"inventory.json").read_text(encoding="utf-8"))
    qc=json.loads((OUT/"distribution"/"preflight.json").read_text("utf-8"))
    checks={r[0]["file"]:r for r in qc}
    records=[]
    for row in rows:
        path=Path(row["source"])
        check=checks[str(path)]
        if not all(r["integrity_ok"] and r["time_compatible"] for r in check):
            raise ValueError(path)
        with TdmsFile.open(path) as td:
            group,=td.groups()
            channels=group.channels()
            if len(channels)!=12 or any(len(ch)!=r["samples"] for ch,r in zip(channels,check)):
                raise ValueError("Source differs from checked metadata")
            for state,start,end in sections(row["group"],row["duration_s"]):
                key=f'{row["tag"]}_{state}'
                folder=DEST/"cache"/key
                folder.mkdir(parents=True,exist_ok=True)
                meta=dict(key=key,tag=row["tag"],group=row["group"],state=state,
                          start_s=start,end_s=end,source=str(path),
                          source_bytes=path.stat().st_size,channels=[c.name for c in channels])
                for i,ch in enumerate(channels,1):
                    target=folder/f"ch{i:02d}.npz"
                    if not target.exists():
                        x=ch[round(start*FS):round(end*FS)].astype(float)
                        np.savez_compressed(target,**channel_spectrum(x))
                        del x
                (folder/"metadata.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
                records.append(meta)
                print(f"{key}: 12 channels complete ({end-start:.3f} s)",flush=True)
    (DEST/"inventory.json").write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding="utf-8")


def peaks_table(records):
    rows=[];summary=[]
    reference={}
    for ch in range(1,13):
        with np.load(DEST/"cache"/records[0]["key"]/f"ch{ch:02d}.npz") as z:
            reference[ch]=int(np.argmax(z["psd"][1:])+1)
    for r in records:
        for ch in range(1,13):
            with np.load(DEST/"cache"/r["key"]/f"ch{ch:02d}.npz") as z:
                p=z["psd"];f=np.arange(len(p),dtype=float)
                power=p.copy();power[0]=0
                cumulative=np.cumsum(power)/power.sum()
                top=signal.find_peaks(p)[0]
                top=top[top>0]
                top=top[np.argsort(p[top])[-12:][::-1]]
                epochs=z["epochs"]
                for rank,k in enumerate(top,1):
                    local=p[max(1,k-100):min(len(p),k+101)]
                    radius=max(100,round(.02*k))
                    lo,hi=max(1,k-radius),min(len(p),k+radius+1)
                    support=[np.argmax(v[lo:hi])+lo for v in epochs[z["epoch_counts"]>0]]
                    rows.append(dict(key=r["key"],state=r["state"],ch=ch,rank=rank,freq_hz=f[k],
                                     psd_db_v2_hz=10*np.log10(p[k]),
                                     local_ratio_db=10*np.log10(p[k]/max(np.median(local),1e-30)),
                                     epoch_search_radius_hz=radius,
                                     epoch_peak_min_hz=min(support),epoch_peak_max_hz=max(support)))
                track=z["dominant_track"]
                val,cnt=np.unique(track,return_counts=True)
                j=cnt.argmax()
                anchor=reference[ch]
                radius=max(3,round(anchor*.04))
                lo,hi=max(1,anchor-radius),min(len(p),anchor+radius+1)
                ridge=np.argmax(p[lo:hi])+lo
                lf=z["fft_low_f"];la=z["fft_low_amp"]
                search=(lf>=.05)&(lf<=2)
                low_at=np.argmax(la[search])
                summary.append(dict(key=r["key"],ch=ch,state=r["state"],seconds=float(z["samples"])/FS,
                                    dc_v=float(z["dc"]),raw_ac_rms_mv=float(z["raw_sd"])*1000,
                                    welch_non_dc_rms_mv=np.sqrt(power.sum())*1000,
                                    f10_hz=f[np.searchsorted(cumulative,.1)],
                                    f50_hz=f[np.searchsorted(cumulative,.5)],
                                    f90_hz=f[np.searchsorted(cumulative,.9)],
                                    f99_hz=f[np.searchsorted(cumulative,.99)],
                                    dominant_mode_hz=val[j],dominant_mode_fraction=cnt[j]/len(track),
                                    reference_ridge_hz=ridge,reference_search_center_hz=anchor,
                                    low_fft_max_0p05_2hz=lf[search][low_at],
                                    low_fft_peak_uv=la[search][low_at]*1e6,
                                    top_line_hz=f[top[0]]))
    pd.DataFrame(rows).to_csv(DEST/"peaks.csv",index=False)
    pd.DataFrame(summary).to_csv(DEST/"power_structure.csv",index=False)


def plots(records):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":8})
    peaks=pd.read_csv(DEST/"peaks.csv")
    pages=[]
    for ch in range(1,13):
        fig,axes=plt.subplots(2,3,figsize=(16,8),layout="constrained")
        for r in records:
            color="#777777" if r["state"]=="bg" else "#b56131" if "侧面" in r["group"] else "#146b85"
            with np.load(DEST/"cache"/r["key"]/f"ch{ch:02d}.npz") as z:
                axes[0,0].loglog(z["fft_f"],z["fft_amp"]*1e6,color=color,alpha=.6,lw=.6)
                axes[0,1].loglog(z["fft_low_f"][1:],z["fft_low_amp"][1:]*1e6,color=color,alpha=.65,lw=.8)
                f=np.arange(len(z["psd"]),dtype=float)
                p=z["psd"]
                fx,py=thin_peak(f[1:],p[1:])
                axes[0,2].semilogx(fx,10*np.log10(np.maximum(py,1e-30)),color=color,alpha=.65,lw=.65)
                axes[1,0].semilogx(z["low_psd_f"][1:],10*np.log10(z["low_psd"][1:]),color=color,alpha=.65,lw=.8)
                q=p.copy();q[0]=0
                axes[1,1].semilogx(f[1:],100*np.cumsum(q)[1:]/q.sum(),color=color,alpha=.7,lw=.8)
        # No prior target band: strongest pooled peak chooses a 2 kHz local view.
        pk=peaks[(peaks.ch==ch)&(peaks.freq_hz>100)]
        strongest=pk.sort_values("psd_db_v2_hz",ascending=False).iloc[0].freq_hz
        left=max(0,strongest-1000);right=min(FS/2,strongest+1000)
        for r in records:
            color="#777777" if r["state"]=="bg" else "#b56131" if "侧面" in r["group"] else "#146b85"
            with np.load(DEST/"cache"/r["key"]/f"ch{ch:02d}.npz") as z:
                ix=np.arange(int(left),int(right)+1)
                axes[1,2].plot(ix/1000,10*np.log10(z["psd"][ix]),color=color,alpha=.65,lw=.7)
        titles=["完整段 FFT（全带峰值保留显示）","完整段 FFT：低频","1 s Welch PSD：全带",
                "8 s Welch PSD：低频","累积非直流功率占比","最强谱峰附近：原 PSD 网格"]
        for ax,title in zip(axes.flat,titles):
            ax.set_title(title);ax.grid(alpha=.2)
        for ax in axes.flat:
            ax.set_xlabel("频率 (Hz)")
        axes[1,2].set_xlabel("频率 (kHz)")
        axes[0,0].set_ylabel("单边峰值幅度 (µV)")
        axes[0,1].set_ylabel("单边峰值幅度 (µV)")
        for ax in (axes[0,2],axes[1,0],axes[1,2]):
            ax.set_ylabel("PSD (dB re 1 V²/Hz)")
        axes[1,1].set_ylabel("累计功率 (%)")
        fig.suptitle(f"TC2 电池标定 CH{ch}｜灰：背景，蓝：正面循环，橙：侧面循环｜各文件单独计算后叠加")
        name=f"ch{ch:02d}_survey.png"
        fig.savefig(DEST/name,dpi=145);plt.close(fig);pages.append(name)

    # Per-file overlays stay selectable rather than only an opaque all-file montage.
    for ch in range(1,13):
        fig,axes=plt.subplots(2,2,figsize=(14,7),layout="constrained")
        for i,r in enumerate(records):
            with np.load(DEST/"cache"/r["key"]/f"ch{ch:02d}.npz") as z:
                f=np.arange(len(z["psd"]))
                fx,py=thin_peak(f[1:],z["psd"][1:])
                for ax in axes.flat[:2]:
                    ax.plot(fx/1000,10*np.log10(py),lw=.65,label=r["key"])
                axes[1,0].plot(z["fft_low_f"][1:],z["fft_low_amp"][1:]*1e6,lw=.8,label=r["key"])
                q=z["psd"].copy();q[0]=0
                axes[1,1].plot(f[1:]/1000,100*np.cumsum(q)[1:]/q.sum(),lw=.8)
        axes[0,0].set(title="全带 PSD 文件叠加",xlabel="kHz",ylabel="dB re 1 V²/Hz")
        axes[0,1].set(title="全带最强峰局部（相同文件颜色）",xlabel="kHz",ylabel="dB re 1 V²/Hz")
        pk=peaks[(peaks.ch==ch)&(peaks.freq_hz>100)]
        at=pk.sort_values("psd_db_v2_hz",ascending=False).iloc[0].freq_hz/1000
        axes[0,1].set_xlim(max(0,at-1),min(200,at+1))
        axes[1,0].set(xlim=(0,2),title="完整段 FFT：0–2 Hz",xlabel="Hz",ylabel="µV")
        axes[1,1].set(title="累积功率",xlabel="kHz",ylabel="%")
        fig.legend(*axes[0,0].get_legend_handles_labels(),loc="outside lower center",ncol=5,fontsize=7)
        fig.suptitle(f"CH{ch}：文件身份标注叠加（全带曲线为峰值保留显示）")
        name=f"ch{ch:02d}_files.png";fig.savefig(DEST/name,dpi=135);plt.close(fig);pages.append(name)
    html="<html lang='zh-CN'><meta charset='utf-8'><h1>TC2 电池标定频谱结构</h1>"
    html+="<p>12 道，13 文件／15 状态段；未滤波。每道先看 survey，再看 files。详见 README.md。</p>"
    html+="".join(f"<p><a href='{p}'>{escape(p)}</a></p>" for p in pages)
    (DEST/"index.html").write_text(html+"</html>",encoding="utf-8")


def candidate_followup(records):
    """Post-survey description, not an independent confirmation test."""
    rows=[]
    for r in records:
        for ch in range(1,13):
            with np.load(DEST/"cache"/r["key"]/f"ch{ch:02d}.npz") as z:
                p=z["psd"][42200:42261]
                rows.append(dict(key=r["key"],state=r["state"],ch=ch,
                                 peak_hz=int(p.argmax())+42200,
                                 peak_psd_db=10*np.log10(p.max()),
                                 local_rms_uv=np.sqrt(p.sum())*1e6))
    pd.DataFrame(rows).to_csv(DEST/"posthoc_42k_description.csv",index=False)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--report-only",action="store_true")
    args=parser.parse_args()
    DEST.mkdir(exist_ok=True)
    if not args.report_only:
        extract()
    records=json.loads((DEST/"inventory.json").read_text("utf-8"))
    peaks_table(records)
    candidate_followup(records)
    plots(records)


if __name__=="__main__":
    main()
