"""Show all five windowed time traces in each angle-channel cell."""
import numpy as np
import pandas as pd

from haishi_20261125_battery_compare import NOMINAL
from sea_angle_20261130_extract import OUT
from shape_plots import plt


def draw(groups, device, metric):
    is_rms = metric=="rms"
    fig, axes = plt.subplots(8,12,figsize=(21,12),sharex=True,sharey="col")
    fig.subplots_adjust(left=.073,right=.991,top=.901,bottom=.106,wspace=.12,hspace=.23)
    colors = ("#d98373","#ce6a5a","#8e1d22","#db917b","#c95855") if is_rms else (
        "#78aeb8","#5990a5","#12516c","#88b2bb","#407f98")
    limit = max(len(x) for records in groups.values() for x in records)*.1
    for i,(beta,records) in enumerate(sorted(groups.items())):
        for j in range(12):
            ax=axes[i,j]
            ax.axvspan(*NOMINAL[1],color="#ae9b79",alpha=.15,lw=0,zorder=0)
            for k,x in enumerate(records):
                t=(np.arange(len(x))+.5)*.1
                ax.plot(t,x[:,j],color=colors[k],alpha=.92 if k==2 else .50,
                        lw=.90 if k==2 else .48,zorder=4 if k==2 else 3)
            if is_rms:
                ax.set_yscale("log")
            else:
                ax.ticklabel_format(axis="y",style="plain",useOffset=False)
                ax.locator_params(axis="y",nbins=3)
            ax.tick_params(axis="both",labelsize=7,length=2,pad=1)
            # Put one set of voltage ticks atop each column to avoid crowding.
            ax.tick_params(axis="y",labelleft=(i==0 or j==0))
            if i==0:
                ax.set_title(f"CH{j+1}",fontsize=11,pad=5)
            if j==0:
                ax.set_ylabel(f"{beta}°",fontsize=11,rotation=0,labelpad=23,va="center")
    axes[-1,0].set_xlim(0,limit)
    axes[-1,0].set_xticks(np.arange(0,limit,5))
    name = "0.1 s 窗内 RMS（mV，对数纵轴）" if is_rms else "0.1 s 窗均值（绝对电压 V）"
    fig.suptitle(f"{device} | 11 月 30 日、16 V、1.6 m | {name}",fontsize=19,y=.973)
    fig.supxlabel("文件内采集时间 (s) | 同一通道跨角度共用纵轴；不同通道各自缩放。",y=.056)
    fig.text(.5,.027,"每格叠加 5 条完整记录，深色为按时间排序的第 3 条；阴影为上一图所用的固定 5.5–7.7 s，不表示逐条事件已对齐。",
             ha="center",fontsize=10)
    fig.savefig(OUT/f"{device}_{metric}_time_cells.png",dpi=170)
    plt.close(fig)


def main():
    df=pd.read_csv(OUT/"inventory_qc.csv")
    df=df[(df.distance==1.6)&~df.blank&df.error.isna()]
    assert len(df)==80 and df.groupby(["device","beta"]).size().eq(5).all()
    for device, d in df.groupby("device"):
        all_traces={"mean":{},"rms":{}}
        for beta,g in d.groupby("beta"):
            for r in g.sort_values("tag").itertuples():
                with np.load(OUT/"cache"/(r.tag+".npz")) as z:
                    all_traces["mean"].setdefault(int(beta),[]).append(z["dc"]/1000)
                    all_traces["rms"].setdefault(int(beta),[]).append(z["rms"])
        for metric, groups in all_traces.items():
            draw(groups,device,metric)


if __name__=="__main__":
    main()
