"""Plot file-level rule crossings, preserving the no-assessment state."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    folder=p.parse_args().folder
    table=pd.read_csv(folder/"rule_hits.csv")
    labels={"battery_weak":"11.20 电池弱响应","independent_blank":"独立空白",
            "sea_high":"11.25 海试 16 V","sea_angle":"11.30 海试 45°",
            "cathodic":"电化学对照","pump_switch":"水泵启停",
            "pump_powered_stop":"水泵通电停机","tank_15kv":"水塔 15 kV","tank_10kv":"水塔 10 kV"}
    headings={"pulse":"同步强瞬态","dip":"反复下冲","narrow":"单带增强",
              "co_gain":"邻带共增","drift":"峰位漂移","drift_and_energy":"漂移伴能量变",
              "unknown":"未知偏离","pump":"水泵候选"}
    vals=table[list(headings)].to_numpy()
    img=np.full(vals.shape,np.nan)
    for i,j in np.ndindex(vals.shape):
        q=str(vals[i,j])
        if "/" in q:
            a,b=map(int,q.split("/"))
            img[i,j]=a/b if b else np.nan
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":10})
    fig,ax=plt.subplots(figsize=(11,5.5),layout="constrained")
    cmap=plt.colormaps["Reds"].copy()
    cmap.set_bad("#dedfe1")
    im=ax.imshow(img,vmin=0,vmax=1,aspect="auto",cmap=cmap)
    ax.set(xticks=range(len(headings)),xticklabels=list(headings.values()),
           yticks=range(len(table)),yticklabels=[labels.get(x,x) for x in table.group],
           title="五分支混合回放 | 每格为至少触发一次的记录数 / 可评估记录数")
    for i,j in np.ndindex(vals.shape):
        a=img[i,j]
        ax.text(j,i,vals[i,j] if np.isfinite(a) else "未评估",ha="center",va="center",
                color="white" if np.isfinite(a) and a>.6 else "#17262f")
    fig.colorbar(im,ax=ax,label="触发记录比例")
    fig.supxlabel("一条记录可触发多列；非对角触发不等于物理来源误报。开发样本，不是独立验收。")
    dest=folder/"mixed_rule_hits.png"
    if dest.exists():
        raise FileExistsError(dest)
    fig.savefig(dest,dpi=180)
    plt.close(fig)
    plot_timeline(folder)


def plot_timeline(folder):
    selected={"20261117155138":"水塔 15 kV","20261125142357":"海试 16 V",
              "20261120151736":"电池标定","20261112221636":"水泵启停（前 75 s）"}
    names=["synchronous_transient","repeated_voltage_dips","isolated_band_gain",
           "line_and_neighbors_gain","unknown_deviation","pump_running_candidate"]
    ylabels=["多路瞬态","反复下冲","单带增强","邻带共增","未知偏离","水泵运行"]
    fig,axes=plt.subplots(len(selected),1,figsize=(12,8.5),layout="constrained")
    for ax,(tag,title) in zip(axes,selected.items()):
        rows=[json.loads(line) for line in (folder/(tag+".jsonl")).read_text("utf8").splitlines()]
        for i,kind in enumerate(names):
            e=[r["confirmed_s"] for r in rows if r.get("kind")==kind and r.get("status")=="rule_match"]
            ax.scatter(e,[i]*len(e),s=14)
        for r in rows:
            if r.get("record")=="pump_window" and r.get("state")=="run":
                ax.axvspan(r["end_s"]-5,r["end_s"],color="#8061a5",alpha=.14,lw=0)
        ax.set(yticks=range(len(names)),yticklabels=ylabels,xlim=(0,max([r.get("confirmed_s",0) for r in rows]+
                [rows[-1]["replay_time_s"]+float(rows[0]["background_prefix"] or 0)])),
               title=title,ylim=(-.6,5.6),xlabel="文件内时间 (s)：圆点为判定确认时刻")
        ax.grid(axis="x",alpha=.2)
    fig.suptitle("不同响应分支的时间证据 | 不以触发波形推断物理源")
    fig.savefig(folder/"mixed_timeline.png",dpi=175)
    plt.close(fig)


if __name__=="__main__":
    main()
