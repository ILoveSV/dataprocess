"""Summarize the existing 11/20 battery time-domain results in one figure."""

import numpy as np
import pandas as pd

from battery_20261120_stack import (
    DEST as STACK,
    OUT,
    PHASE,
    PRIMARY,
    cycle_statistics,
    phase_profiles,
    plt,
)

DEST = OUT / "time_response_summary"
EXAMPLE = "151237"


def cycle_traces():
    cycles = pd.read_csv(STACK / "cycles.csv", dtype={"tag": str})
    assert cycles.state.value_counts().to_dict() == {"active": 33, "bg": 17}
    traces = {"active": [], "bg": []}
    for tag, rows in cycles.groupby("tag", sort=False):
        with np.load(OUT / "cache" / f"{tag}.npz") as z:
            ms = z["ms_dc"].astype(np.float64) * 1e6
        cs = np.vstack((np.zeros(12), np.cumsum(ms, axis=0)))
        for state, g in rows.groupby("state", sort=False):
            a, b, c = (np.rint(g[k].to_numpy()*1000).astype(int) for k in ("start_s", "mid_s", "end_s"))
            profiles, _ = cycle_statistics(phase_profiles(cs, zip(a,b,c,g.starting_polarity)))
            traces[state].append(profiles.mean(axis=0))
    assert [len(traces[k]) for k in ("active", "bg")] == [11,4]
    return np.stack(traces["active"]), np.stack(traces["bg"])


def plot(active, background):
    plt.rcParams.update({"font.family":"Microsoft YaHei", "axes.unicode_minus":False, "font.size":10,
                         "axes.spines.top":False, "axes.spines.right":False})
    fig = plt.figure(figsize=(13.5,7.7),layout="constrained")
    gs = fig.add_gridspec(2,2,height_ratios=(.92,1))
    first = fig.add_subplot(gs[0,:])
    ax = fig.add_subplot(gs[1,0])
    detail = fig.add_subplot(gs[1,1],sharey=ax)

    with np.load(OUT / "cache" / f"{EXAMPLE}.npz") as z:
        v = z["dc"][:,7] * 1e3
    t = (np.arange(len(v))+.5)/10
    edges = pd.read_csv(OUT / "ch8_edges.csv",dtype={"tag":str})
    first_edge = float(edges.loc[edges.tag.eq(EXAMPLE),"time_s"].min())
    first.plot(t,v,color="#1d646c",lw=1.28)
    first.axvline(first_edge,color="#a65134",ls="--",lw=1)
    first.text(first_edge-1,.09,"首个明显下跳 54.9 s",transform=first.get_xaxis_transform(),
               ha="right",color="#a65134",fontsize=9)
    first.set(title="A  CH8 电平响应｜同一记录先背景、后循环（151237）",ylabel="100 ms 均值（mV）",
              xlabel="文件内时间（s）",xlim=(0,len(v)/10))
    first.grid(axis="y",alpha=.2)

    pulse = active.mean(axis=0)
    for axis in (ax,detail):
        axis.axvspan(0,5,color="#e6eff0",alpha=.8,lw=0)
        axis.axvline(5,color=".55",ls=":",lw=.8)
        axis.axhline(0,color=".55",lw=.65)
        axis.set(xlim=(0,10),xticks=[0,2.5,5,7.5,10],xlabel="对齐后的周期位置（等效秒）")
        axis.grid(axis="y",alpha=.16)
    x = 10*PHASE
    for j in PRIMARY:
        highlight = j == 9
        ax.plot(x,pulse[:,j],color="#a44730" if highlight else "#627582",lw=1.45 if highlight else .78,
                alpha=1 if highlight else .6,label="CH10" if highlight else None)
    ax.set(title="B  10 个普通通道｜33 个循环，11 份文件等权",ylabel="叠加后的相对电压（µV）")
    ax.legend(loc="upper right",frameon=False)

    for i,y in enumerate(background[:,:,9]):
        detail.plot(x,y,color="#667984",alpha=.58,lw=.9,label="4 个背景段：按相同节奏伪对齐" if i==0 else None)
    detail.plot(x,pulse[:,9],color="#a44730",lw=1.6,label="CH10：实际循环对齐")
    detail.set(title="C  CH10｜循环曲线与单段背景对照",ylabel="叠加后的相对电压（µV）")
    detail.legend(loc="upper right",frameon=False,fontsize=8.5)
    fig.suptitle("TC2 电池电源标定｜CH8 电平随通断往复，普通通道未见稳定的同步电平差",fontsize=15)
    fig.supxlabel("B/C：0 为 CH8 下跳，5 为上跳；先去周期均值，再在文件内平均。两下图采用同一纵轴。",fontsize=9)
    fig.savefig(DEST / "battery_time_response_summary.png",dpi=180)
    plt.close(fig)


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    plot(*cycle_traces())


if __name__ == "__main__":
    main()
