"""Create the three wide evidence pages for the sensor-model PDF."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.signal import butter, sosfiltfilt

from inspect_raw_excursions import ROOT, FS, channels, segment
from validate_output_model import DEST as OUT, recover
from fit_sea_dip_recovery import fit, shape
from fit_narrowline_envelope import fits as envelope_fits


DEST=ROOT/"output/pdf"
TEAL="#126777"
BLUE="#3a6987"
ORANGE="#ac633d"
plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,
                     "pdf.fonttype":42,"axes.spines.top":False,"axes.spines.right":False})


def find_raw(prefix):
    for root in (Path("D:/Lab/raw"),Path("E:/Lab/raw")):
        q=list(root.rglob(prefix if prefix.endswith(".tdms") else prefix+"*.tdms"))
        if q:
            p,=q
            return p
    raise FileNotFoundError(prefix)


def frame(num,title,subtitle):
    fig,ax=plt.subplots(2,2,figsize=(907.09/72,510.24/72))
    fig.subplots_adjust(left=.092,right=.956,top=.767,bottom=.145,wspace=.32,hspace=.50)
    fig.text(.048,.944,"传感器特性建模   /   实验配图",color=TEAL,fontsize=11,weight="bold")
    fig.text(.048,.880,title,color="#192e39",fontsize=22,weight="bold")
    fig.text(.048,.823,subtitle,color="#435566",fontsize=10)
    fig.add_artist(plt.Line2D([.048,.954],[.802,.802],transform=fig.transFigure,color="#a3bec4",lw=.8))
    fig.text(.954,.034,f"原稿第 {num} 页  /  图证 {num}A",ha="right",fontsize=9,color=TEAL)
    return fig,ax


def band(ax,x,fs,step,scale=1):
    n=len(x)//step
    z=x[:n*step].reshape(n,step)
    t=(np.arange(n)+.5)*step/fs
    ax.fill_between(t,z.min(axis=1)*scale,z.max(axis=1)*scale,color=BLUE,alpha=.82,lw=0)
    ax.set(xlim=(0,t[-1]+step/(2*fs)))


def style(fig,ax,n,caption):
    for a in ax.flat:
        a.grid(alpha=.17)
        a.tick_params(labelsize=8)
        a.xaxis.label.set_size(9)
        a.yaxis.label.set_size(9)
        a.title.set_fontsize(10)
    fig.text(.048,.056,caption,fontsize=8.1,color="#435566")
    fig.savefig(DEST/f"sensor_evidence_{n}.pdf")
    fig.savefig(DEST/f"sensor_evidence_{n}.png",dpi=150)
    plt.close(fig)


def page2():
    p=find_raw("20261112220828")
    fig,ax=frame(2,"周期活动：整体波形与共同节拍","11.12 水泵 TC2 · 3 m · 通电停泵背景 · 同一条记录的前 80 s")
    with channels(p) as ch:
        x=segment(ch[0],0,80)
    mean=np.median(x[:FS])
    band(ax[0,0],x-mean,FS,FS//100,1000)
    ax[0,0].set(title="实测整体时域 · CH1",xlabel="记录时间 (s)",ylabel="相对电压 (mV)")
    y=x[10*FS:10*FS+FS//1000]
    ax[1,0].plot(np.arange(len(y))/FS*1000,(y-mean)*1000,color=BLUE,lw=.9)
    ax[1,0].set(title="同一记录局部 · 10 s 处的 1 ms",xlabel="局部时间 (ms)",ylabel="相对电压 (mV)")
    d=pd.read_csv(ROOT/"analysis/pump_fundamental_drift_80s/tracks.csv")
    for k,g in d.groupby("ch"):
        ax[0,1].plot(g.time_s,g.relative_pct,lw=.7,alpha=.55)
        ax[1,1].plot(g.time_s,g.relative_pct-g.common_pct,lw=.7,alpha=.65)
    q=d.drop_duplicates("time_s")
    ax[0,1].plot(q.time_s,q.common_pct,color="#222",lw=1.8,label="共同节拍估计")
    ax[0,1].legend(fontsize=8)
    ax[0,1].set(title="基频跟踪及共同趋势",xlabel="记录时间 (s)",ylabel="相对基频变化 (%)")
    ax[1,1].axhline(0,color=".55",ls="--",lw=.7)
    ax[1,1].set(title="扣除共同节拍后的各道偏离",xlabel="记录时间 (s)",ylabel="基频差 (百分点)")
    style(fig,ax,2,"左上为每 10 ms 原始样点的最小–最大范围；右图每点用 1 s 原始数据估计基频，黑线为普通通道中位趋势。")


def page3():
    fig,ax=frame(3,"附加瞬态：整体响应与恢复拟合","水塔盐水高压与海试样件：左列看事件在整段中的位置，右列看同一记录的恢复细节")
    scores,t,examples,ix,w,events=recover()
    x0=events[events.ch.eq(2)].iloc[0]
    a=pd.read_csv(ROOT/"experiments/202611_tank_e/array_events.csv")
    e=a[a.filename.eq(x0.file)].sort_values("score").iloc[-1]
    with channels(find_raw(x0.file)) as ch:
        c=ch[1]
        v=c[:]
    band(ax[0,0],v-np.median(v[:FS]),FS,FS//500)
    ax[0,0].axvline(e.t_s,color=ORANGE,ls="--",lw=1)
    ax[0,0].set(title="水塔 TC1 · 15 kV · CH2 整条记录",xlabel="记录时间 (s)",ylabel="相对电压 (V)")
    ex=examples[2]
    ax[0,1].plot(t,ex["raw"],".",color="#222",ms=3.1,label="留出实测")
    ax[0,1].plot(t,ex["ramp"],color=TEAL,lw=1.5,label="斜坡")
    ax[0,1].plot(t,ex["exp"],"--",color=ORANGE,lw=1.2,label="指数")
    ax[0,1].set(xlim=(0,62),title="水塔留一事件拟合 · 斜坡优于指数",xlabel="距跳变时间 (µs)",
                ylabel="下探深度归一化")
    ax[0,1].legend(fontsize=8)
    d=pd.read_csv(OUT/"sea_dip_recovery_fits.csv")
    r=d[(d.width_us.between(200,270))&d.depth_v.between(4,8)].sort_values("ripple_holdout")
    r=r.iloc[len(r)//2]
    with channels(find_raw(r.file)) as ch:
        v=ch[11][:]
    base=np.median(v[FS:round(2.8*FS)])
    band(ax[1,0],v-base,FS,FS//500)
    ax[1,0].axvline(r.t_s,color=ORANGE,ls="--",lw=1)
    ax[1,0].set(title="海试 TC1 · 16 V · CH12 整条记录",xlabel="记录时间 (s)",ylabel="相对电压 (V)")
    k=round(r.t_s*FS)
    u=np.arange(round(r.width_us/2.5)+1)*2.5
    y=(base-v[k:k+len(u)])/r.depth_v
    j=int(len(u)*.6)
    p=fit(u[:j],y[:j],"ripple")
    ax[1,1].axvspan(0,u[j-1],color="#dcebee",alpha=.65,label="拟合区")
    ax[1,1].plot(u,y,".",color="#222",ms=3,label="实测")
    ax[1,1].plot(u,shape(u,p),color=TEAL,lw=1.4,label="回升＋振荡")
    ax[1,1].set(title="海试回升拟合 · 白区用于预测检验",xlabel="距最低点时间 (µs)",
                ylabel="下探深度归一化")
    ax[1,1].legend(fontsize=7.5)
    style(fig,ax,3,"左列竖线标记相应事件，色带为每 2 ms 原始样点范围。水塔 8 次留一误差中位数：斜坡 1.9%，指数 8.3%。")


def page4():
    fig,ax=frame(4,"窄带增强调制：时域对照与包络拟合","11.20 电池标定 TC2 CH6 · 左列同一原始记录前 33 s · 右列 11 条记录的边沿对照")
    p=find_raw("20261120152806")
    with channels(p) as ch:
        x=segment(ch[5],0,33)
    edges=pd.read_csv(ROOT/"analysis/battery_20261120/ch8_edges.csv")
    edges=edges[(edges.tag==152806)&(edges.time_s<33)]
    band(ax[0,0],x-np.median(x[:FS]),FS,FS//100,1000)
    sos=butter(3,[42200,42260],fs=FS,btype="bandpass",output="sos")
    y=sosfiltfilt(sos,x-x.mean())
    band(ax[1,0],y,FS,FS//1000,1e6)
    for a in ax[:,0]:
        for e in edges.itertuples():
            a.axvline(e.time_s,color=ORANGE,ls="--" if e.delta_mv<0 else ":",lw=.7)
    ax[0,0].set(title="未经滤波的整体时域",xlabel="记录时间 (s)",ylabel="相对电压 (mV)")
    ax[1,0].set(title="同段 42.20–42.26 kHz 带内波形",xlabel="记录时间 (s)",ylabel="带通电压 (µV)")
    d=pd.read_csv(OUT/"battery_envelope.csv")
    _,q=envelope_fits(d[d.window_ms.eq(50)])
    for a,(kind,win,t,z,s,f) in zip(ax[:,1],sorted(q,key=lambda r:r[0],reverse=True)):
        a.plot(t,z,color=BLUE,lw=1,label="实测中位")
        a.plot(t,s,"--",color="#292929",lw=1,label="阶跃＋估计窗")
        a.plot(t,f,":",color=ORANGE,lw=1.5,label="一阶响应＋估计窗")
        a.axvline(0,color=".6",lw=.7)
        a.set(xlim=(-.32,.32),title=("窄带包络建立" if kind=="on" else "窄带包络消退 · 按完成比例显示"),
              xlabel="距 CH8 参考边沿 (s)",ylabel="归一化变化")
        a.legend(fontsize=7)
    style(fig,ax,4,"两段时域图的尺度不同。右列用 50 ms 解调窗；消退曲线由 0 到 1 表示振幅由高变低，未据此指定器件时间常数。")


def tank_overview():
    with channels(find_raw("20261117155138")) as ch:
        x=ch[1][:]
    base=np.median(x[:FS])
    near=round(3.0265*FS)
    j=near-800+np.argmax(abs(np.diff(x[near-800:near+800])))+1
    fig,ax=plt.subplots(figsize=(10.2,4.8),layout="constrained")
    band(ax,x-base,FS,FS//500)
    delta=x[j]-base
    ax.vlines(j/FS,0,delta,color=ORANGE,lw=1.35)
    ax.plot(j/FS,delta,"o",color=ORANGE,ms=4)
    ax.set(title="水塔 TC1 · 盐水 15 kV · CH2 整条记录",xlabel="记录时间 (s)",
           ylabel="相对前段基线的原始电压 (V)",ylim=(delta-1,1))
    ax.annotate(f"{j/FS:.6f} s",xy=(j/FS,delta),xytext=(9,-4),textcoords="offset points",
                fontsize=9,color=ORANGE)
    ax.grid(alpha=.15)
    a=ax.inset_axes([.47,.21,.47,.53])
    offsets=np.arange(-8,33)
    a.plot(offsets/FS*1e6,x[j+offsets]-base,".-",color=ORANGE,lw=1,ms=4)
    a.axvline(0,color=".5",ls=":",lw=.8)
    a.set(title="下探处放大 · 原始采样点",xlabel="距最大跳变时间 (µs)",ylabel="相对电压 (V)")
    a.tick_params(labelsize=8)
    a.grid(alpha=.18)
    DEST.mkdir(parents=True,exist_ok=True)
    fig.savefig(DEST/"tank_ch2_overview_with_dip.png",dpi=175)
    plt.close(fig)


if __name__=="__main__":
    DEST.mkdir(parents=True,exist_ok=True)
    page2()
    page3()
    page4()
