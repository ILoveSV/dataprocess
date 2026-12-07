"""Draw the fixed four-scale original-sample groups for ordinary channels and CH8."""
import argparse
import json
from pathlib import Path

import numpy as np
from matplotlib import ticker
from nptdms import TdmsFile

from plot_battery_background_scales import ARCHIVE, FS, OUT, TAGS
from shape_plots import plt

SOURCE = Path("D:/Lab/raw/海试样件/403测试-距离1.63m/TC2/空白背景") / f"{TAGS[0]}.tdms"
START_S = 5
SETTINGS = ((.0012, "1.2 ms", "1p2ms"), (.01, "10 ms", "10ms"),
            (.1, "100 ms", "100ms"), (1., "1 s", "1s"))
GROUPS = {"ch1_ch4": (1, 4), "ch8": (8,)}
CHANNELS = tuple(dict.fromkeys(ch for group in GROUPS.values() for ch in group))
COLORS = {1: "#126a77", 4: "#a24c2a", 8: "#69508e"}


def read_voltage(source):
    meta = json.loads((ARCHIVE/"cache"/f"{TAGS[0]}.json").read_text(encoding="utf-8"))
    if source.stat().st_size != meta["bytes"]:
        raise ValueError("Source size does not match the archived recording")
    with TdmsFile.open(source) as td:
        group, = td.groups()
        selected = [group.channels()[ch-1] for ch in CHANNELS]
        for no, ch in zip(CHANNELS, selected):
            if (ch.properties["NI_ChannelName"] != meta["qc"][no-1]["channel"]
                    or str(ch.properties["wf_start_time"]) != meta["start"]
                    or not np.isclose(ch.properties["wf_increment"]*FS, 1, atol=0, rtol=1e-9)
                    or len(ch) != meta["n"]):
                raise ValueError(f"Unexpected metadata for CH{no}")
        count=round(max(w[0] for w in SETTINGS)*FS)
        start=round(START_S*FS)
        voltage = {no: ch[start:start+count] for no,ch in zip(CHANNELS,selected)}
    if any(len(x)!=count or not np.isfinite(x).all() for x in voltage.values()):
        raise ValueError("Incomplete raw plot interval")
    return voltage, meta


def plot_original_line(ax, x, color, factor=1, offset=0):
    # Overlap by one sample to preserve the joining segment at chunk boundaries.
    n=len(x)
    for start in range(0,n-1,60_000):
        stop=min(start+60_001,n)
        ax.plot((np.arange(start,stop)/FS+offset)*factor,x[start:stop],color=color,
                lw=1.35 if n<=600 else .85 if n<=4000 else .62,
                antialiased=n<=40_000,solid_capstyle="butt",scalex=False,scaley=False)


def raw_panel(axes, channels, voltage, limits, duration, compact=False):
    n=round(duration*FS)
    unit, factor = ("ms",1000) if duration<1 else ("s",1)
    for ax, ch, ylim in zip(axes,channels,limits):
        x=voltage[ch][:n]
        plot_original_line(ax,x,COLORS[ch],factor=factor)
        ax.set(xlim=(0,duration*factor),ylim=ylim,ylabel=f"CH{ch}（V）")
        ax.yaxis.set_major_locator(ticker.MaxNLocator(4 if compact else 5))
        ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("%.3f"))
    for ax in axes[:-1]:
        ax.tick_params(labelbottom=False)
    axes[-1].set_xlabel(f"自文件 {START_S:.3f} s 起算（{unit}）")


def write_group(out, channels, voltage):
    out.mkdir(parents=True,exist_ok=True)
    span=max(np.ptp(voltage[ch]) for ch in channels)*1.10
    centers=[(voltage[ch].min()+voltage[ch].max())/2 for ch in channels]
    limits=[(mid-span/2,mid+span/2) for mid in centers]
    channel_label="、".join(f"CH{ch}" for ch in channels)
    context=f"TC2 {channel_label}  |  11 月 24 日 16:34:36 空白背景  |  400 kSa/s"
    num_ch=len(channels)
    for duration,label,tag in SETTINGS:
        fig,axes=plt.subplots(num_ch,1,figsize=(12.8,7.2 if num_ch>1 else 4.8),
                              sharex=True,layout="constrained",squeeze=False)
        raw_panel(axes[:,0],channels,voltage,limits,duration)
        fig.suptitle(f"原始采样点图像组 · {label}\n{context}",fontsize=16)
        fig.savefig(out/f"raw_{tag}.png",dpi=150)
        plt.close(fig)
    fig=plt.figure(figsize=(16,9),layout="constrained")
    grid=fig.add_gridspec(2,2)
    for i,(duration,label,_) in enumerate(SETTINGS):
        panel=grid[i//2,i%2].subgridspec(num_ch,1,hspace=.03)
        axes=[fig.add_subplot(panel[j]) for j in range(num_ch)]
        raw_panel(axes,channels,voltage,limits,duration,compact=True)
        axes[0].set_title(label,loc="left",fontsize=14)
    fig.suptitle(f"原始采样点图像组\n{context}",fontsize=17)
    fig.savefig(out/"raw_sample_group.png",dpi=150)
    plt.close(fig)
    return limits


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,default=SOURCE)
    args=parser.parse_args()
    out=OUT/"raw_sample_groups"
    out.mkdir(parents=True,exist_ok=True)
    plt.rcParams.update({"font.size":12,"axes.spines.top":False,"axes.spines.right":False,
                         "path.simplify":False})
    voltage, meta=read_voltage(args.source)
    groups={key:dict(channels=channels,limits_v=write_group(out/key,channels,voltage))
            for key,channels in GROUPS.items()}
    manifest=dict(source=str(args.source.resolve()),source_bytes=meta["bytes"],start_s=START_S,
                  sample_rate=FS,groups=groups,
                  windows=[dict(seconds=d,samples_per_channel=round(d*FS),file=f"raw_{tag}.png",
                                rendering="polyline through every native sample")
                           for d,_,tag in SETTINGS])
    (out/"provenance.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print(len(voltage[8]), "original points per channel; generated two four-scale groups")


if __name__=="__main__":
    main()
