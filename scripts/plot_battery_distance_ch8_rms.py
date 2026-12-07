"""Plot matched voltage/distance records for the Nov 25 TC2 battery experiment."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from nptdms import TdmsFile

from battery_narrowband_realtime_report import FS, SIZE, NOV25, OUT, TARGET, paired_power
from shape_plots import plt

ROOTS=(Path("D:/Lab/raw/海试样件"),Path("E:/水下信号探测/海试样件"))
GROUPS={8:("右前方/TC2/8V-1.6m","右前方/TC2/8V-4m/β-0"),
        16:("右前方/TC2/16V/1.6m/β-0","右前方/TC2/16V/4m/β-0")}
CHANNELS=(2,4,6,8)
COLORS=("#17738a","#987343","#2a774a","#6c5493")


def representative(table, condition):
    q=table[table.condition.eq(condition)&table.channel.eq(6)&~table.clean].sort_values(["mid_uv","tag"])
    if len(q)!=5 or not np.isfinite(q.mid_uv).all():
        raise ValueError(f"Expected five records with estimable CH6 plateaus: {condition}")
    return q.iloc[2]


def load(row,meta,raw):
    name=Path(meta["source"]).name
    path=Path(meta["source"])
    if not path.is_file():
        path=raw[name]
    with np.load(NOV25/"cache"/f'{meta["tag"]}.npz') as z:
        f=z["local_hz"]
        sel=(f>=TARGET[0])&(f<=TARGET[1])
        band=z["local"][:,np.asarray(CHANNELS)-1][:,:,sel].sum(2)
        narrow=np.sqrt(paired_power(band))*1e6
        dc=z["dc"][:,7]*1e3
        wide=z["rms"][:,np.asarray(CHANNELS)-1]*1e3
    with TdmsFile.open(path) as td:
        g,=td.groups()
        c=g.channels()[7]
        if (c.properties["NI_ChannelName"]!="cDAQ9188-1B5105DMod2/ai3"
                or not np.isclose(FS*c.properties["wf_increment"],1)
                or len(c)//SIZE!=len(dc) or td.file_status.incomplete_final_segment):
            raise ValueError(f"Unexpected raw CH8 metadata: {path}")
        b=c[:len(dc)*SIZE].reshape(-1,SIZE)
        np.testing.assert_allclose(b.mean(1)*1e3,dc,atol=.00003)
        lo,hi=b.min(1)*1e3,b.max(1)*1e3
    edges=[float(row.switch0_s),float(row.switch1_s)] if row.reference=="CH8_DC" else []
    return dict(path=path,tag=meta["tag"],duration=meta["duration"],lo=lo,hi=hi,mean=dc,
                narrow=narrow,wide=wide,edges=edges)


def panel(voltage,records,mode="narrow"):
    n=len(CHANNELS)
    fig,axes=plt.subplots(n+1,2,figsize=(13.8,10.6),layout="constrained",
                         sharex="all",sharey="row",height_ratios=[1.43]+[1]*n)
    fig.get_layout_engine().set(rect=(0,0,1,.923))
    for j,(r,distance) in enumerate(zip(records,("1.6 m","4 m"))):
        t=(np.arange(len(r["mean"]))+.5)*.1
        a=axes[0,j]
        a.fill_between(t,r["lo"],r["hi"],color="#527888",alpha=.24,lw=0)
        a.plot(t,r["mean"],color="#173c50",lw=1.0)
        string="CH8 参考边沿可定位" if r["edges"] else "CH8 无可确认参考边沿"
        a.set_title(f"{distance}  |  {r['tag'][-6:]}  |  {string}",fontsize=11,loc="left",pad=5)
        x=(np.arange(len(r[mode]))+1)*.2 if mode=="narrow" else t
        for k,c in enumerate(CHANNELS):
            ax=axes[k+1,j]
            ax.plot(x,r[mode][:,k],color=COLORS[k],lw=1.0)
            if mode=="narrow" and (voltage==16 or c==8):
                ax.set_yscale("log")
        for ax in axes[:,j]:
            ax.axvspan(5.5,7.7,color="#b2c8a2",alpha=.24,lw=0,zorder=-1)
            for edge in r["edges"]:
                ax.axvline(edge,color="#986641",ls="--",lw=.8)
            ax.grid(axis="y",alpha=.2)
        axes[-1,j].set_xlabel("文件内时间（s）")
    axes[0,0].set_ylabel("CH8 电压（mV）")
    unit="µV" if mode=="narrow" else "mV"
    for k,c in enumerate(CHANNELS):
        axes[k+1,0].set_ylabel(f"CH{c} RMS（{unit}）")
    axes[-1,0].set_xlim(0,np.ceil(max(r["duration"] for r in records)))
    title="42.23 kHz 窄带 RMS" if mode=="narrow" else "去均值宽带 RMS"
    fig.suptitle(f"11 月 25 日电池标定 · TC2 右前方 · {voltage} V\nCH8 时域电压与 {title}",
                 y=.988,fontsize=16,fontweight="bold")
    legend=[Line2D([],[],color="#173c50",label="0.1 s 电压均值"),
            Patch(facecolor="#527888",alpha=.24,label="0.1 s 原始最小–最大值"),
            Line2D([],[],color="#986641",ls="--",label="CH8 参考边沿（非电源时标）"),
            Patch(facecolor="#b2c8a2",alpha=.24,label="名义中段（非实测通电标签）")]
    fig.legend(handles=legend,ncol=4,loc="upper center",bbox_to_anchor=(.5,.947),
               fontsize=8.5,frameon=False,borderaxespad=0)
    text=("窄带为 42,200–42,260 Hz，各 0.2 s 一点，画在窗结束时刻。"
          if mode=="narrow" else "宽带为每个 0.1 s 窗的原始电压去均值 RMS。")
    fig.supxlabel(text+"同一行左右共用纵轴；每组各取 5 条中的 CH6 中段中位代表。",fontsize=9,color=".35")
    target=OUT/f"distance_{voltage}v_ch8_{mode}.png"
    fig.savefig(target,dpi=155)
    plt.close(fig)


def main():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,
                         "axes.spines.top":False,"axes.spines.right":False})
    OUT.mkdir(parents=True,exist_ok=True)
    table=pd.read_csv(NOV25/"42k_by_file_channel.csv",dtype={"tag":str})
    items={m["tag"]:m for m in json.loads((NOV25/"inventory.json").read_text("utf-8"))}
    raw={p.name:p for root in ROOTS[::-1] for p in root.rglob("20261125*.tdms")}
    for voltage,conditions in GROUPS.items():
        rows=[representative(table,c) for c in conditions]
        records=[load(r,items[r.tag],raw) for r in rows]
        for r in rows:
            print(voltage,r.tag,r.condition,"CH6 pre/mid/post",r.pre_uv,r.mid_uv,r.post_uv)
        panel(voltage,records)
        if voltage==8:
            panel(voltage,records,mode="wide")


if __name__=="__main__":
    main()
