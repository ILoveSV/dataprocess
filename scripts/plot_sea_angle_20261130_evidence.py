"""Show per-record response and the CH8 reference for the eight-angle sweep."""
import numpy as np
import pandas as pd

from haishi_20261125_battery_compare import fit_ch8_dc
from sea_angle_20261130_extract import OUT
from shape_plots import plt


def points(ax, data, channels, title):
    for j, (ch,color) in enumerate(zip(channels,["#b74a3c","#247489","#78613d","#575271"])):
        d=data[data.ch==ch]
        for i,(angle,g) in enumerate(d.groupby("beta")):
            v=g.sort_values("tag").db.to_numpy()
            x=i+(j-(len(channels)-1)/2)*.17
            ax.scatter(x+np.linspace(-.025,.025,len(v)),v,s=17,color=color,alpha=.75,
                       label=f"CH{ch}" if i==0 else None)
            ax.plot([x-.065,x+.065],[np.median(v)]*2,color=color,lw=2)
    ax.axhline(0,color="#818181",lw=.8)
    ax.set(xticks=np.arange(8),xticklabels=[f"{a}°" for a in sorted(data.beta.unique())],
           xlabel="目录角度 β",ylabel="激励段相对前段 RMS 增幅 (dB)",title=title)
    ax.legend(frameon=False,ncol=len(channels),loc="upper left")


def main():
    df=pd.read_csv(OUT/"per_file_channel.csv")
    df=df[(df["mode"]=="fixed")&(df.distance==1.6)]
    fig,axes=plt.subplots(2,2,figsize=(13.6,8.1),layout="constrained")
    ax=axes[0,0]
    refs=df[(df.device=="TC2")&(df.ch==8)]
    colors=plt.get_cmap("tab10")
    for i,(beta,g) in enumerate(refs[~refs.blank].groupby("beta")):
        for j,r in enumerate(g.sort_values("tag").itertuples()):
            with np.load(OUT/"cache"/(r.tag+".npz")) as z:
                v=z["dc"][:,7]
            t=(np.arange(len(v))+.5)/10
            _,edge,_,slots,_=fit_ch8_dc(t,v)
            pre=(t>=slots[0][0])&(t<=slots[0][1])
            ax.plot(t-edge,v-np.median(v[pre]),lw=.85,alpha=.45,color=colors(i),
                    label=f"{beta:.0f}°" if j==0 else None)
    for j,r in enumerate(refs[refs.blank].itertuples()):
        with np.load(OUT/"cache"/(r.tag+".npz")) as z:
            v=z["dc"][:,7]
        t=(np.arange(len(v))+.5)/10
        ax.plot(t-4.5,v-np.median(v[(t>=1)&(t<=2.8)]),color="#666666",alpha=.25,lw=.8,
                label="空白（固定平移）" if j==0 else None)
    ax.axvline(0,color="#303030",ls=":",lw=.9)
    ax.set(xlim=(-3,8),xlabel="距 CH8 下降沿的时间 (s)",ylabel="相对前段电平 (mV)",
           title="A   TC2 CH8：激励 40 条对齐，空白 16 条对照")
    ax.legend(ncol=3,fontsize=8,frameon=False,loc="lower right")
    points(axes[0,1],df[(df.device=="TC1")&~df.blank],(12,),"B   TC1 CH12：强响应只集中在部分角度")
    points(axes[1,0],df[(df.device=="TC1")&~df.blank],(1,2,4,5),"C   TC1：180° 时换成 CH1、CH2、CH4、CH5 增强")
    points(axes[1,1],df[(df.device=="TC2")&~df.blank],(1,2,9,12),"D   TC2：45° 的 CH9 与 225° 的 CH1、CH2")
    fig.suptitle("11 月 30 日，16 V、1.6 m，八角度阵列证据",fontsize=16)
    fig.supxlabel("B–D：每个点是一条完整记录，每角度 5 条；短横线是组中位数。A 为电平，B–D 为 0.1 s 窗内 RMS 的 P90。")
    fig.savefig(OUT/"angle_evidence_records.png",dpi=170)
    plt.close(fig)


if __name__=="__main__":
    main()
