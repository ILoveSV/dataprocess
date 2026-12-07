"""Resolve the 42 kHz screen against CH3's moving fifth harmonic."""
import numpy as np
from nptdms import TdmsFile
from scipy.fft import rfft
from scipy.ndimage import uniform_filter1d

from seawater_20261126_analyze import COLORS, load_all, pair, save, plt
from seawater_20261126_extract import FS, OUT

HANN = np.hanning(FS+1)[:-1]
NORM = 2/(FS*np.sum(HANN**2))
FREQ0 = np.arange(8390,8510)
FREQ42 = np.arange(41900,42501)
FIXED = (FREQ42>=42190)&(FREQ42<42270)


def native_bins(meta, number, base=FREQ0, peaks=FREQ42):
    slices = []
    with TdmsFile.open(meta["source"]) as f:
        g, = f.groups()
        ch = g.channels()[number-1]
        n=len(ch)//FS
        for a in range(0,n,8):
            b=min(a+8,n)
            x=ch[a*FS:b*FS].reshape(-1,FS)
            if len(x)!=b-a or not np.isfinite(x).all():
                raise ValueError("Raw series extraction failed")
            p=abs(rfft((x-x.mean(1)[:,None])*HANN,axis=1))**2*NORM
            slices.append((p[:,base],p[:,peaks]))
    return tuple(np.concatenate(x) for x in zip(*slices))


def refine(x,k):
    r=np.arange(len(x))
    a,b,c=np.log(np.maximum(x[r[:,None],k[:,None]+[-1,0,1]],1e-40)).T
    return k+.5*(a-c)/np.minimum(a-2*b+c,-1e-20)


def track(p0,p42,base=FREQ0,peaks=FREQ42,order=5):
    k=p0[:,1:-1].argmax(axis=1)+1
    f0=refine(p0,k)+base[0]
    around=abs(peaks[None,:]-order*f0[:,None])<=5
    if not np.all(around.any(1)):
        raise ValueError("Harmonic is outside the audited frequency range")
    center=np.where(around,p42,-1).argmax(axis=1)
    f5=refine(p42,center)+peaks[0]
    power=(p42*(abs(peaks[None,:]-f5[:,None])<=4)).sum(1)
    fixed=p42[:,(peaks>=42190)&(peaks<42270)].sum(1)
    return f0,f5,power,fixed


def main():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    data=[q for q in load_all() if q["meta"]["device"]=="TC2"]
    if len(data)!=6:
        raise ValueError("Expected six TC2 records")
    summary=[]; native={}; raw2={}
    for q in data:
        m=q["meta"]
        tr=track(*native_bins(m,3))
        native[m["tag"]]=tr
        f0,f5,p,fixed=tr
        rr=dict(tag=m["tag"],angle=m["angle"],blank=m["blank"],
                f0_range_hz=[float(f0.min()),float(f0.max())],f5_range_hz=[float(f5.min()),float(f5.max())],
                abs_error_5f0_95_hz=float(np.quantile(abs(f5-5*f0),.95)),
                harmonic_rms_mv=float(np.median(np.sqrt(p))*1000),
                fixed_band_rms_mv=float(np.median(np.sqrt(fixed))*1000))
        summary.append(rr)
        print(rr,flush=True)
        if m["angle"]==0:
            raw2[m["blank"]]=native_bins(m,2)[1]
    save("tc2_ch3_harmonic_check.json",summary)

    targets=sorted([q for q in data if not q["meta"]["blank"]],key=lambda q:q["meta"]["angle"])
    fig,axes=plt.subplots(3,3,figsize=(14.7,8.1),layout="constrained")
    for i,q in enumerate(targets):
        r=pair(q,data)
        for item,color,label in [(q,COLORS[0],"目标目录"),(r,COLORS[1],"同角度空白")]:
            f0,f5,p,fixed=native[item["meta"]["tag"]]
            x=np.arange(len(f5))+.5
            axes[0,i].plot(x,5*f0,ls="--",lw=1.15,color=color,alpha=.65)
            axes[0,i].plot(x,f5,lw=.9,color=color,label=label)
            axes[1,i].plot(x,np.sqrt(p)*1e3,color=color,label=label)
            axes[2,i].plot(x,np.maximum(np.sqrt(fixed)*1e6,1e-3),color=color,label=label)
        axes[0,i].axhspan(42190,42270,color=".65",alpha=.21,lw=0)
        axes[0,i].set_title(f"1.15 m / β{q['meta']['angle']}")
        axes[0,i].set(ylim=(41995,42405))
        axes[1,i].set(ylim=(0,2.3))
        axes[2,i].set(yscale="log",ylim=(.8,3400),xlabel="各文件的相对时间（s）")
        for a in axes[:,i]:a.set_xlim(0,150);a.grid(alpha=.18)
    axes[0,0].legend(loc="best",fontsize=8)
    for a,l in zip(axes[:,0],["第五阶峰频率（Hz）","跟踪峰 RMS（mV）","固定频带 RMS（µV）"]):
        a.set_ylabel(l)
    fig.suptitle("TC2 CH3：固定 42.23 kHz 频带的增幅来自第五谐波落入带内\n"
                 "虚线：5 × 本通道基频；实线：实测峰；灰带：42190–42270 Hz。空白与目标不是同时采集。",
                 fontsize=14,fontweight="bold")
    fig.savefig(OUT/"tc2_ch3_harmonic_check.png",dpi=152)
    plt.close(fig)

    p=raw2[False]; q=raw2[True]
    mm=np.sqrt(p[:,FIXED].sum(1))*1e6
    ref=np.sqrt(q[:,FIXED].sum(1))*1e6
    ridge=np.argmax(uniform_filter1d(p,41,axis=1),axis=1)+FREQ42[0]
    wide=np.sqrt(p.sum(1))*1e6
    wide_blank=np.sqrt(q.sum(1))*1e6
    results={"same_file_early_rms_uv":float(np.median(mm[:15])),"same_file_80_115_rms_uv":float(np.median(mm[80:115])),
             "same_file_last20_rms_uv":float(np.median(mm[-20:])),"blank_rms_uv":float(np.median(ref)),
             "blank_max_rms_uv":float(ref.max()),
             "wide_41900_42500_rms_uv_early_middle_late_blank":[float(np.median(x)) for x in (wide[:15],wide[80:115],wide[-20:],wide_blank)],
             "ridge_median_hz_early_middle_late":[float(np.median(x)) for x in (ridge[:15],ridge[80:115],ridge[-20:])]}
    save("tc2_beta0_ch2_candidate.json",results)
    print(results)
    fig,axes=plt.subplots(2,1,figsize=(11.3,7.0),layout="constrained")
    a=axes[0]
    db=10*np.log10(np.maximum(p,1e-30))
    im=a.imshow(db.T,aspect="auto",origin="lower",extent=(0,len(p),FREQ42[0]-.5,FREQ42[-1]+.5),
             vmin=np.percentile(db,22),vmax=np.percentile(db,99.5),interpolation="nearest",cmap="viridis")
    fig.colorbar(im,ax=a,label="功率谱密度（dB，相对 1 V²/Hz）")
    a.set(ylabel="频率（Hz）",title="CH2：1 s 功率谱，虚线框出 42.19–42.27 kHz")
    for f in (42190,42270):a.axhline(f,ls="--",color="white",lw=.75)
    b=axes[1]
    b.plot(np.arange(len(mm))+.5,mm,color=COLORS[0],label="目标目录记录")
    b.plot(np.arange(len(ref))+.5,ref,color=COLORS[1],label="同角度空白（独立文件）")
    b.axhline(ref.max(),color=COLORS[1],lw=.7,ls=":",label="短空白最大值")
    b.axvspan(80,115,alpha=.12,color="#55904b",label="用于描述的增强段")
    b.set(xlim=(0,len(mm)),xlabel="各文件的相对时间（s）",ylabel="固定频带 RMS（µV）")
    b.legend(fontsize=8,loc="upper left"); b.grid(alpha=.18)
    fig.suptitle("TC2  1.15 m / β0  CH2：漂移成分穿过固定 42.23 kHz 频带",
                 fontsize=14,fontweight="bold")
    fig.savefig(OUT/"tc2_beta0_ch2_candidate.png",dpi=152)
    plt.close(fig)


def verify_near_tc1():
    data=[q for q in load_all() if q["meta"]["device"]=="TC1"]
    base=np.arange(6900,7250)
    peaks=np.arange(41200,43601)
    candidates=[q for q in data if q["meta"]["distance"]==.1 or q["meta"]["blank"]]
    rows=[]
    for q in candidates:
        m=q["meta"]
        f0,f6,p,fixed=track(*native_bins(m,3,base,peaks),base,peaks,6)
        rows.append(dict(tag=m["tag"],distance=m["distance"],angle=m["angle"],blank=m["blank"],
                         harmonic_rms_mv=float(np.median(np.sqrt(p))*1000),
                         range_hz=[float(f6.min()),float(f6.max())],
                         abs_error_6f0_95_hz=float(np.quantile(abs(f6-6*f0),.95))))
    save("tc1_ch3_harmonic_check.json",rows)
    print(rows)


if __name__=="__main__":
    main()
    verify_near_tc1()
