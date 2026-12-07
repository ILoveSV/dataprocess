"""Evidence figures for pages 2-4 of the reordered response-model deck."""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.signal import butter, sosfiltfilt

from build_sensor_model_figures import (DEST, FS, OUT, ROOT, BLUE, TEAL, ORANGE,
                                        band, channels, envelope_fits, find_raw,
                                        fit, frame, recover, segment, shape)


def save(fig,ax,n,note):
    for a in ax.flat:
        a.grid(alpha=.16)
        a.tick_params(labelsize=8)
        a.xaxis.label.set_size(9)
        a.yaxis.label.set_size(9)
        a.title.set_fontsize(10)
    fig.text(.048,.055,note,fontsize=8.1,color="#435566")
    base=DEST/f"sensor_reorder_evidence_{n}"
    fig.savefig(base.with_suffix(".pdf"))
    fig.savefig(base.with_suffix(".png"),dpi=150)
    plt.close(fig)


def narrow():
    fig,ax=frame(2,"持续窄带响应：整段带通电压与包络拟合",
                 "左列为当时实测的 42.20–42.26 kHz 带通电压；右列为电池 CH6 通断边沿的包络模型。")
    sos=butter(3,[42200,42260],fs=FS,btype="bandpass",output="sos")
    for a,key,length,title in [
        (ax[0,0],"20261120152806",33,"电池 TC2 CH6 · 前 33 s"),
        (ax[1,0],"20261130161825",14,"海试 TC1 CH6 · 前 14 s")]:
        with channels(find_raw(key)) as ch:
            x=segment(ch[5],0,length)
        y=sosfiltfilt(sos,x-x.mean())
        band(a,y,FS,FS//1000,1e6)
        a.set(title=title,xlabel="记录时间 (s)",ylabel="带通电压 (µV)")
    d=pd.read_csv(OUT/"battery_envelope.csv")
    _,curves=envelope_fits(d[d.window_ms.eq(50)])
    for a,(kind,_,t,z,s,f) in zip(ax[:,1],sorted(curves,key=lambda r:r[0],reverse=True)):
        a.plot(t,z,color=BLUE,lw=1,label="实测中位")
        a.plot(t,s,"--",color="#292929",lw=1,label="阶跃＋估计窗")
        a.plot(t,f,":",color=ORANGE,lw=1.5,label="一阶响应＋估计窗")
        a.axvline(0,color=".6",lw=.7)
        a.set(xlim=(-.32,.32),title=("电池窄线建立" if kind=="on" else "电池窄线消退 · 完成比例"),
              xlabel="距 CH8 参考边沿 (s)",ylabel="归一化变化")
        a.legend(fontsize=7)
    save(fig,ax,2,"时域色带为每 1 ms 带通电压的最小–最大范围；两图纵轴不同。拟合用 50 ms 估计窗，未辨识器件时间常数。")


def tank():
    fig,ax=frame(3,"水塔短时强瞬态：原始下探与斜坡验证",
                 "TC1 · 盐水 15 kV · CH2；左列是同一条记录全程与局部原始采样，右列是回升模型验证。")
    _,t,ex,ix,w,events=recover()
    r=events[events.ch.eq(2)].iloc[0]
    with channels(find_raw(r.file)) as ch:
        x=ch[1][:]
    b=np.median(x[:FS])
    a=round(3.0265*FS)
    j=a-800+np.argmax(abs(np.diff(x[a-800:a+800])))+1
    band(ax[0,0],x-b,FS,FS//500)
    ax[0,0].vlines(j/FS,0,x[j]-b,color=ORANGE,lw=1.4)
    ax[0,0].plot(j/FS,x[j]-b,"o",color=ORANGE,ms=3.3)
    ax[0,0].set(title=f"整条原始记录 · 标出 {j/FS:.6f} s 下探",
                xlabel="记录时间 (s)",ylabel="相对电压 (V)")
    q=np.arange(-12,34)
    ax[1,0].plot(q*2.5,x[j+q]-b,".-",color=ORANGE,ms=3.3,lw=1)
    ax[1,0].set(title="同一下探放大 · 每点间隔 2.5 µs",xlabel="距最大跳变时间 (µs)",ylabel="相对电压 (V)")
    for k,y in ex[2].items():
        if k in ("raw","exp","ramp"):
            ls,c,lab={"raw":(".","#222","留出实测"),"exp":("--",ORANGE,"指数"),"ramp":("-",TEAL,"斜坡")}[k]
            ax[0,1].plot(t,y,ls,color=c,lw=1.4,label=lab)
    ax[0,1].set(xlim=(0,60),title="用另七次拟合，预测本次恢复",xlabel="距最大跳变时间 (µs)",ylabel="归一化下探")
    ax[0,1].legend(fontsize=8)
    for y in w[events.ch.eq(2)]:
        ax[1,1].plot(ix*2.5,y,color=BLUE,alpha=.55,lw=1)
    ax[1,1].set(xlim=(-7,60),title="CH2 八次实测回升叠加",xlabel="距最大跳变时间 (µs)",ylabel="归一化下探")
    save(fig,ax,3,"左上用实测下探点标明整段位置；左下是原始采样。水塔 CH2 八次留一误差中位数：斜坡 1.9%，单指数 8.3%。")


def deep():
    fig,ax=frame(4,"海试反复深下探：单段拟合与共同恢复",
                 "TC1 · 16 V · CH12；同一条实测记录的整体跃迁和局部拟合，以及五条记录的共同动力学检验。")
    d=pd.read_csv(OUT/"sea_dip_recovery_fits.csv")
    d=d[d.width_us.between(200,270)&d.depth_v.between(4,8)].sort_values("ripple_holdout")
    r=d.iloc[len(d)//2]
    with channels(find_raw(r.file)) as ch:
        x=ch[11][:]
    b=np.median(x[FS:round(2.8*FS)])
    band(ax[0,0],x-b,FS,FS//500)
    ax[0,0].axvline(r.t_s,color=ORANGE,ls="--",lw=1)
    ax[0,0].set(title="整条原始记录 · 成串深下探",xlabel="记录时间 (s)",ylabel="相对电压 (V)")
    j=round(r.t_s*FS)
    u=np.arange(round(r.width_us/2.5)+1)*2.5
    y=(b-x[j:j+len(u)])/r.depth_v
    k=int(len(u)*.6)
    ax[0,1].axvspan(0,u[k-1],color="#dcebee",alpha=.65,label="拟合区")
    ax[0,1].plot(u,y,".",color="#222",ms=3,label="实测")
    for key,c,ls,lab in [("ramp",ORANGE,"--","单斜坡"),("ripple",TEAL,"-","回升＋振荡")]:
        ax[0,1].plot(u,shape(u,fit(u[:k],y[:k],key)),ls,color=c,lw=1.15,label=lab)
    ax[0,1].set(title="标记事件的单段拟合 · 白区留出",xlabel="距最低点时间 (µs)",ylabel="归一化下探")
    ax[0,1].legend(fontsize=7)
    g=pd.read_csv(OUT/"excitable_strong_events.csv").query('gap_us == 500').dropna(subset=["width_us"])
    ax[1,0].scatter(g.depth,g.width_us,s=4,color=BLUE,alpha=.16)
    g=g.assign(depth_grp=pd.qcut(g.depth,4))
    q=g.groupby("depth_grp",observed=True)[["depth","width_us"]].median()
    ax[1,0].plot(q.depth,q.width_us,"o-",color=ORANGE,lw=1.6)
    ax[1,0].set(title="下探越深，恢复至 25% 越慢",xlabel="下探深度 (V)",ylabel="恢复时间 (µs)",
                ylim=(0,600))
    outside=int(g.width_us.gt(600).sum())
    ax[1,0].text(.99,.96,f"{outside} 个长尾点超出纵轴",transform=ax[1,0].transAxes,
                 ha="right",va="top",fontsize=7.5,color="#435566")
    scores=pd.read_csv(OUT/"recovery_dynamics_scores_17.csv")
    med=scores.groupby(["file","kind"]).trend_rmse.median().unstack()*100
    cols=["exp","ramp","power","depth"]
    for _,row in med.iterrows():
        ax[1,1].plot(range(4),row[cols],".-",alpha=.65)
    ax[1,1].set(xticks=range(4),xticklabels=["指数","恒速","F(x)","F(x,A)"],
                ylabel="误差 (%下探峰值)",title="共同恢复方程 · 五条整记录留出")
    save(fig,ax,4,"右上只用前 60% 拟合；120 段后 40% 的中位误差：单斜坡 13.0%，加振荡 7.0%。右下每条线是一条留出记录。")


if __name__=="__main__":
    DEST.mkdir(parents=True,exist_ok=True)
    narrow()
    tank()
    deep()
