"""Plot CH8 as the state reference above every other channel's selected band."""

import json

import numpy as np
import pandas as pd

from battery_20261120_stack import DEST as STACK, plt
from battery_best_band_by_channel import CHANNELS, DEST, OUT, read_bands
from battery_comb_report import timing


TAG = "154256"


def main():
    table = pd.read_csv(DEST / "best_by_channel.csv").set_index("channel")
    assert tuple(table.index) == CHANNELS and (table.center_hz % 10 == 0).all()
    row = next(r for r in json.loads((OUT/"inventory.json").read_text("utf-8")) if r["tag"]==TAG)
    edges = pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    cycles = pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    intervals, _, _ = timing(row,edges,cycles)
    markers = edges[edges.tag.eq(TAG)]
    t, p = read_bands(row,{ch:np.array([table.loc[ch,"center_hz"]//10]) for ch in CHANNELS})
    rms = {ch:np.sqrt(x[:,0])*1e6 for ch,x in p.items()}
    with np.load(OUT/"cache"/f"{TAG}.npz") as z:
        ref = z["dc"][:,7]*1e3
    tr = (np.arange(len(ref))+.5)/10
    common_limit = 5*np.ceil(max(max(y) for ch,y in rms.items() if ch!=5)/5)
    ch5_limit = max(common_limit,5*np.ceil(max(rms[5])/5))

    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":10,
                         "axes.spines.top":False,"axes.spines.right":False})
    fig,axes = plt.subplots(12,1,figsize=(13.2,12),sharex=True,
                           gridspec_kw={"height_ratios":[1.55]+[1]*11,"hspace":.12})
    fig.subplots_adjust(left=.20,right=.98,top=.92,bottom=.09)
    fig.suptitle("TC2 电池标定｜CH8 通断参考与其他 11 道窄带 RMS",fontsize=17,y=.978)
    fig.text(.5,.947,"同一记录 154256：先循环，后背景｜均用文件内采集时间",ha="center",fontsize=11)
    for ax in axes:
        for lo,hi,key in intervals:
            if key=="down_plateau":
                ax.axvspan(lo,hi,color="#218599",alpha=.12,lw=0)
        for event in markers.itertuples():
            ax.axvline(event.time_s,color="#397f8a" if event.polarity<0 else "#a2603e",
                       lw=.75,ls="--",alpha=.52,zorder=2)
        ax.grid(axis="y",alpha=.17)
        ax.set_xlim(0,row["duration_s"])
        ax.tick_params(length=2,labelsize=8)
    first = axes[0]
    first.plot(tr,ref,color="#4c3c30",lw=1.35,zorder=3)
    first.set_ylabel("CH8  通断参考\n100 ms 电压均值（mV）",rotation=0,ha="right",va="center",labelpad=13)
    first.set_yticks([105,115,125])
    for ax,ch in zip(axes[1:],CHANNELS):
        tone = "#127284" if ch==6 else "#7a7f84" if ch in (9,10) else "#32637b"
        ax.plot(t,rms[ch],color=tone,lw=1.13 if ch==6 else .86,zorder=3)
        name = f"CH{ch:02d}  {table.loc[ch,'center_hz']/1000:.3f} kHz"
        if ch==5 and ch5_limit!=common_limit:
            name += f"\n独立量程：0–{ch5_limit:.0f} µV"
        elif ch in (9,10):
            name += "\n弱候选"
        elif ch==11:
            name += "\n诊断道"
        ax.set_ylabel(name,rotation=0,ha="right",va="center",labelpad=13,color=tone)
        ax.set_ylim(0,ch5_limit if ch==5 else common_limit)
        ax.set_yticks([0,20,40] if ch==5 and ch5_limit!=common_limit else [0,common_limit/3,2*common_limit/3])
    axes[-1].set_xticks(np.arange(0,80,10))
    axes[-1].set_xlabel("文件内时间（s）")
    fig.text(.5,.048,"浅蓝：下跳后纳入统计的稳定平台；蓝、橙虚线：CH8 下跳、上跳。",ha="center",fontsize=9)
    fig.text(.5,.028,f"下方为窄带 RMS（µV），每 0.2 s 一点；除 CH5 外统一 0–{common_limit:.0f} µV，不去趋势。",
             ha="center",fontsize=9)
    fig.savefig(DEST / "154256_ch8_reference_and_all_channel_rms.png",dpi=175)
    plt.close(fig)
    pd.DataFrame({"time_s":t, **{f"ch{ch:02d}_{int(table.loc[ch,'center_hz'])}hz_rms_uv":x
                                for ch,x in rms.items()}}).to_csv(
        DEST/"154256_all_channel_best_band_rms.csv",index=False,encoding="utf-8-sig")
    print(f"Shared RMS scale: 0 to {common_limit:.0f} uV; CH5: 0 to {ch5_limit:.0f} uV. Trace maxima:",
          {ch:round(float(max(a)),2) for ch,a in rms.items()},flush=True)


if __name__=="__main__":
    main()
