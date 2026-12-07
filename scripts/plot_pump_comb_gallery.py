"""Visualize the cached 4 m pump comb audit without re-reading TDMS."""

import numpy as np
import pandas as pd

from pump_comb_audit import META, OUT
from shape_plots import plt

RUN, CTRL = "#14786F", "#AF582C"
LABELS = {
    "5_100Hz": "5–99 Hz", "100Hz_1k": "100–999 Hz", "1_20k": "1–20 kHz",
    "20_80k": "20–80 kHz", "80_200k": "80–200 kHz", "10250_1011Hz": "CH5 · 10.25 kHz 邻域",
    "101577_1011Hz": "101.577 kHz 邻域", "117497_311Hz": "117.497 kHz 邻域",
}
MAIN_BANDS = ["1_20k", "20_80k", "80_200k"]


def shade(a, schedule):
    for r in schedule.itertuples():
        if r.state.startswith("RUN"):
            a.axvspan(r.start_s, r.end_s, color="#ADDBD2" if r.state=="RUN50" else "#E9D197",
                      alpha=.50, lw=0)


def trace(a, data, feature, ch, schedule):
    shade(a, schedule)
    for name, label, color in [("4m1","启停记录",RUN), ("back4","全程通电停机",CTRL)]:
        s = data[(data.case == name) & (data.feature == feature) & (data.ch == ch)]
        s = s[s.center_s <= schedule.end_s.max()].sort_values("center_s")
        a.plot(s.center_s, s.residual_db, "o-", ms=3, lw=1.1, color=color, label=label)
    a.axhline(0, color=".55", lw=.7)


def main():
    schedule = pd.read_csv(META/"state_intervals.csv").query("case=='4m1'")
    data = pd.read_csv(OUT/"windows.csv").query("case in ['4m1','back4'] and not comb_check_failed")
    match = pd.read_csv(OUT/"elapsed_matched.csv").query("case=='4m1'")
    fig, axes = plt.subplots(2,4, figsize=(15,6.4), sharex=True, layout="constrained")
    fig.suptitle("4 m · TC2 · CH5 | 去梳后各频带功率随启停变化", fontsize=14)
    for a,(feat,label) in zip(axes.flat,LABELS.items()):
        trace(a,data,feat,5,schedule)
        a.set_title(label)
    axes[0,0].legend(frameon=False, fontsize=8)
    fig.supylabel("相对各自开头停机功率 (dB) · 各图纵轴独立")
    fig.supxlabel("采集经过时间 (s)  |  青底：稳定 50 Hz；黄底：稳定 30 Hz；橙线始终是独立全停记录",fontsize=10)
    fig.savefig(OUT/"gallery_band_timelines.png",dpi=155)
    plt.close(fig)

    fig, axes = plt.subplots(2,3,figsize=(13.4,7),layout="constrained")
    fig.suptitle("4 m | 去梳后频带大小、是否重叠、是否跨通道同向",fontsize=14)
    stages = [(25,45,"50 Hz①"), (55,70,"中途停机"), (80,90,"50 Hz②"), (100,115,"30 Hz")]
    for j,f in enumerate(MAIN_BANDS):
        a=axes[0,j]
        ds=data[(data.ch==5)&(data.feature==f)]
        for case,c,offset in [("4m1",RUN,-.135),("back4",CTRL,.135)]:
            for i,(lo,hi,title) in enumerate(stages):
                sel=ds[(ds.case==case)&ds.center_s.between(lo,hi,inclusive="left")].residual_db
                a.scatter(i+offset+np.linspace(-.048,.048,len(sel)),sel,color=c,s=20,alpha=.77)
                a.hlines(sel.median(),i+offset-.082,i+offset+.082,color=c,lw=2.2)
        a.axhline(0,color=".55",lw=.75)
        a.set(title=f"CH5 · {LABELS[f]}：逐窗与中位数",xticks=range(4),
              xticklabels=[t for _,_,t in stages],ylabel="相对初始停机 (dB)")
        a.plot([],[],"o",color=RUN,label="启停记录")
        a.plot([],[],"o",color=CTRL,label="全停对照")
        if j==0:
            a.legend(frameon=False,fontsize=8)
        a=axes[1,j]
        shade(a,schedule)
        for ch,c in [(5,RUN),(6,"#5259A3"),(7,"#936127")]:
            s=match[(match.ch==ch)&(match.feature==f)].sort_values("center_s")
            a.plot(s.center_s,s.residual_db_minus_stop,"o",ms=4.5,color=c,label=f"CH{ch}")
        a.axhline(0,color=".55",lw=.75)
        a.set(title=f"{LABELS[f]}：同经过时间配对",xlabel="采集经过时间 (s)",
              xlim=(15,121),ylabel="运行记录减全停对照 (dB)")
        if j==0:
            a.legend(frameon=False,fontsize=8)
    fig.savefig(OUT/"gallery_stage_channels.png",dpi=155)
    plt.close(fig)


if __name__=="__main__":
    main()
