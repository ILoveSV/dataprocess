"""Plot 80 s of exact 100 ms moments for three conventional TC2 channels."""
import csv
import json
from pathlib import Path

import numpy as np
from matplotlib import ticker
from nptdms import TdmsFile

from plot_battery_background_scales import BASE, FS, aggregate
from shape_plots import plt

BATTERY=BASE/"analysis/battery_20261120"
SOURCE=Path("D:/Lab/raw/海试样件/TC2-电池电源标定/403背景2m/20261120150341.193643-1.tdms")
TAG="150341"
CHANNELS=(4,1,5)
COLORS=("#126a77","#68518a","#ad5029")
SECONDS=80
WINDOW=.1
OUT=BATTERY/"three_ordinary_channels_80s"


def main():
    meta=next(r for r in json.loads((BATTERY/"inventory.json").read_text(encoding="utf-8")) if r["tag"]==TAG)
    assert all(str(ch) in meta["good"].split(";") for ch in CHANNELS)
    qc=next(r["qc"] for r in json.loads((BATTERY/"ch8_rms_stack/preflight.json").read_text(encoding="utf-8"))
            if r["tag"]==TAG)
    assert all(qc[ch-1]["integrity_ok"] and qc[ch-1]["time_compatible"] for ch in CHANNELS)
    iw=np.array(CHANNELS)-1
    with np.load(BATTERY/"ch8_rms_stack/moments_1ms"/f"{TAG}.npz") as z:
        means=z["mean_v"][:SECONDS*1000,iw]
        variance=z["variance_v2"][:SECONDS*1000,iw]
    result=tuple(aggregate(means[:,j],variance[:,j],100) for j in range(len(CHANNELS)))
    m,r=np.stack([a[0] for a in result]),np.stack([a[1] for a in result])*1000
    n=round(SECONDS/WINDOW)
    assert m.shape==r.shape==(len(CHANNELS),n)

    # Direct checks on the first, middle and last plotted windows of the moved raw file.
    with TdmsFile.open(SOURCE) as td:
        group,=td.groups()
        for j,i in enumerate(iw):
            ch=group.channels()[i]
            assert ch.properties["NI_ChannelName"]==qc[i]["channel"] and len(ch)==qc[i]["samples"]
            assert str(ch.properties["wf_start_time"])==meta["stamp"] and not td.file_status.incomplete_final_segment
            assert np.isclose(ch.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0)
            width=round(WINDOW*FS)
            for k in (0,n//2,n-1):
                voltage=ch[k*width:(k+1)*width]
                np.testing.assert_allclose([voltage.mean(),voltage.std()*1000],[m[j,k],r[j,k]],rtol=0,atol=1e-9)

    ref=np.median(m,axis=1)
    offset=(m-ref[:,None])*1e6
    rms_center=np.median(r,axis=1)
    top_limit=np.max(abs(offset))*1.08
    rms_halfspan=np.max(abs(r-rms_center[:,None]))*1.22
    t=(np.arange(n)+.5)*WINDOW

    OUT.mkdir(parents=True,exist_ok=True)
    plt.rcParams.update({"font.size":12,"axes.spines.top":False,"axes.spines.right":False})
    fig,axes=plt.subplots(2,3,figsize=(16,9),sharex=True,layout="constrained")
    for j,(ch,color) in enumerate(zip(CHANNELS,COLORS)):
        ax=axes[0,j]
        ax.plot(t,offset[j],lw=.95,color=color)
        ax.axhline(0,color=".5",lw=.8,ls="--")
        ax.set(title=f"CH{ch}  |  工作点 {ref[j]:.6f} V",ylim=(-top_limit,top_limit))
        ax=axes[1,j]
        ax.plot(t,r[j],lw=.84,color=color)
        ax.axhline(rms_center[j],color=".5",lw=.8,ls="--")
        ax.set(title=f"窗内 RMS 中位数 {rms_center[j]:.3f} mV",xlabel="文件内时间（s）",
               xlim=(0,80),xticks=np.arange(0,81,20),
               ylim=(rms_center[j]-rms_halfspan,rms_center[j]+rms_halfspan))
        ax.yaxis.set_major_locator(ticker.MaxNLocator(4))
        ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("%.3f"))
    axes[0,0].set_ylabel("0.1 s 窗均值偏移（µV）")
    axes[1,0].set_ylabel("0.1 s 窗内去均值 RMS（mV）")
    fig.suptitle("三个普通通道的空白背景｜0.1 s 窗均值与窗内 RMS\n"
                 "11 月 20 日 15:03:41 · TC2 · 同一条独立空白 · 前 80 s · 800 个不重叠窗",fontsize=19)
    fig.supxlabel("上排：相对各道工作点，统一零点与纵轴。下排：保留实际 RMS，三道纵轴跨度相同。",fontsize=12)
    fig.savefig(OUT/"three_channel_mean_rms_80s.png",dpi=165)
    plt.close(fig)

    with (OUT/"windows_100ms.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        w=csv.writer(fp)
        w.writerow(["window_start_s","window_center_s","channel","mean_v","working_point_v","mean_offset_uv","rms_mv"])
        for k in range(n):
            for j,ch in enumerate(CHANNELS):
                w.writerow([round(k*WINDOW,4),round(t[k],4),ch,m[j,k],ref[j],offset[j,k],r[j,k]])
    provenance=dict(source=str(SOURCE),channel_order=CHANNELS,rate=FS,start_s=0,end_s=SECONDS,
                    window_s=WINDOW,windows_per_channel=n,working_points_v=ref.tolist(),
                    median_rms_mv=rms_center.tolist(),direct_raw_crosscheck_windows=[0,n//2,n-1])
    (OUT/"provenance.json").write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding="utf-8")
    for ch,point,rms in zip(CHANNELS,ref,rms_center):
        print(f"CH{ch}: {point:.6f} V, {rms:.6f} mV")


if __name__=="__main__":
    main()
