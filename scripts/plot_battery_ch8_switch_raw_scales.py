"""Native voltage around two CH8 response edges in the 2026-11-20 battery cycle."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from matplotlib import ticker
from nptdms import TdmsFile

from plot_battery_background_raw_scales import SETTINGS, plot_original_line
from plot_battery_background_scales import BASE, FS, OUT
from shape_plots import plt

SOURCE=Path("D:/Lab/raw/海试样件/TC2-电池电源标定/403放电2m/放电60s/20261120152806.736137-1.tdms")
BATTERY=BASE/"analysis/battery_20261120"
TAG="152806"
CHANNEL="cDAQ9188-1B5105DMod2/ai3"
DEST=OUT/"raw_sample_groups/ch8_switch_response"
COLORS={-1:"#69508e",1:"#aa4e27"}
LABELS={-1:"下跳",1:"上跳"}
OVERVIEW=(3.7,10.3)


def refine_anchor(x, candidate, direction, start_sample):
    """Locate the steep signed change near the archived edge (for alignment only)."""
    center=round(candidate*FS)-start_sample
    radius=round(.008*FS)
    width=round(.0001*FS)
    left=center-radius-width
    y=x[left:center+radius+width+1]
    s=np.r_[0.,np.cumsum(y)]
    contrast=(s[2*width:]-2*s[width:-width]+s[:-2*width])/width
    return left+width+int(np.argmax(direction*contrast))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel",type=int,choices=(1,8),default=8)
    number=parser.parse_args().channel
    output=DEST if number==8 else DEST.with_name(f"ch{number}_at_ch8_edges")
    output.mkdir(parents=True,exist_ok=True)
    plt.rcParams.update({"font.size":12,"axes.spines.top":False,"axes.spines.right":False,
                         "path.simplify":False})
    with (BATTERY/"ch8_triggered_stack/edges.csv").open(encoding="utf-8-sig",newline="") as fp:
        hits=[r for r in csv.DictReader(fp) if r["tag"]==TAG][:2]
    assert [int(r["polarity"]) for r in hits]==[-1,1]
    with (BATTERY/"ch8_rms_stack/preflight.json").open(encoding="utf-8") as fp:
        qc=next(r["qc"] for r in json.load(fp) if r["tag"]==TAG)
    meta=next(r for r in json.loads((BATTERY/"inventory.json").read_text(encoding="utf-8")) if r["tag"]==TAG)
    assert qc[7]["channel"]==CHANNEL
    assert str(number) in meta["good"].split(";") or number==8
    start, stop=(round(s*FS) for s in OVERVIEW)
    with TdmsFile.open(SOURCE) as td:
        group,=td.groups()
        voltage={}
        for no in dict.fromkeys((8,number)):
            readout=qc[no-1]
            ch=group.channels()[no-1]
            assert readout["integrity_ok"] and readout["time_compatible"]
            assert len(ch)==readout["samples"] and ch.properties["NI_ChannelName"]==readout["channel"]
            assert str(ch.properties["wf_start_time"])==meta["stamp"] and ch.properties["wf_start_offset"]==0
            assert np.isclose(ch.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0)
            voltage[no]=ch[start:stop]
    assert all(len(x)==stop-start and np.isfinite(x).all() for x in voltage.values())
    raw=voltage[number]
    events=[]
    for row in hits:
        direction=int(row["polarity"]); coarse=float(row["time_s"])
        center=refine_anchor(voltage[8],coarse,direction,start)
        events.append((direction,coarse,center))
    pad=np.ptp(raw)*.045
    limits=(raw.min()-pad,raw.max()+pad)

    fig=plt.figure(figsize=(16,9),layout="constrained")
    grid=fig.add_gridspec(2,2)
    for i,(duration,label,_) in enumerate(SETTINGS):
        cell=grid[i//2,i%2].subgridspec(2,1,hspace=.025)
        width=round(duration*FS)
        factor,unit=(1000,"ms") if duration<1 else (1,"s")
        for j,(direction,_,center) in enumerate(events):
            ax=fig.add_subplot(cell[j])
            sample=raw[center-width//2:center+width//2]
            assert len(sample)==width
            plot_original_line(ax,sample,COLORS[direction],factor,offset=-duration/2)
            ax.axvline(0,color=".42",ls="--",lw=.8,zorder=1)
            ax.set(ylim=limits,xlim=(-duration*factor/2,duration*factor/2),
                   ylabel=f"{LABELS[direction]}（V）" if number==8 else f"CH{number}（V）")
            ax.yaxis.set_major_locator(ticker.MaxNLocator(4))
            ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("%.3f"))
            if j==0:
                ax.tick_params(labelbottom=False)
                ax.set_title(label,loc="left",fontsize=14)
            else:
                ax.set_xlabel(f"相对 CH8 边沿（{unit}）")
    title="CH8 电池通断响应" if number==8 else f"普通通道 CH{number} · 与 CH8 边沿同步对照"
    fig.suptitle(title+" · 原始采样点图像组\n"
                 "11 月 20 日 TC2 · 400 kSa/s · 每格上排：CH8 下跳时；下排：CH8 上跳时",fontsize=17)
    fig.savefig(output/"raw_sample_group.png",dpi=150)
    plt.close(fig)

    fig,ax=plt.subplots(figsize=(13,4.6),layout="constrained")
    plot_original_line(ax,raw,"#41747d",offset=OVERVIEW[0])
    for direction,_,center in events:
        sec=(center+start)/FS
        ax.axvline(sec,color=COLORS[direction],ls="--",lw=1.2,label=f"CH8 {LABELS[direction]} 约 {sec:.3f} s")
    ax.set(title=f"CH{number} 原速连线｜标线为 CH8 边沿",xlabel="文件内时间（s）",
           ylabel="原始绝对电压（V）",xlim=OVERVIEW,ylim=limits)
    ax.legend(loc="upper center",ncol=2,frameon=False)
    fig.savefig(output/"raw_edge_context.png",dpi=150)
    plt.close(fig)

    provenance=dict(source=str(SOURCE),channel=qc[number-1]["channel"],trigger_channel=CHANNEL,rate=FS,file_tag=TAG,
                    raw_range_s=OVERVIEW,y_limits_v=limits,
                    edges=[dict(direction=direction,archived_edge_s=coarse,plot_center_s=(center+start)/FS)
                           for direction,coarse,center in events],
                    scales=[dict(seconds=d,samples=round(d*FS)) for d,_,_ in SETTINGS],
                    note="Short signed-contrast locator only sets the alignment. Raw absolute voltage is plotted without any averaging, filtering, rescaling, or subsampling. No independent electrical switching time.")
    (output/"provenance.json").write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding="utf-8")
    print([(LABELS[d],(center+start)/FS) for d,_,center in events],raw.min(),raw.max())


if __name__=="__main__":
    main()
