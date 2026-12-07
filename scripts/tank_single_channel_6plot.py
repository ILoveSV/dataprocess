"""Six diagnostics for irregular TC1 single-channel I-t data."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from analyze_202611_tank_e import smu_trace
from shape_plots import plt
from tank_tc1_single_channel_check import EMPTY, NORTH, OUT, RAW, SALT

DT = .2
MIN_POINTS = 5


def window_stats(t,x):
    edges=np.arange(int(np.floor(t[-1]/DT))+1)*DT
    bins=np.searchsorted(t,edges,side="left")
    mean=np.full(len(edges)-1,np.nan)
    rms=mean.copy()
    for k,(a,b) in enumerate(zip(bins[:-1],bins[1:])):
        if b-a>=MIN_POINTS:
            mean[k]=x[a:b].mean()
            rms[k]=x[a:b].std(ddof=0)
    return edges[:-1]+DT/2,mean,rms


def acf(y):
    shifts=np.arange(1,len(y)//2+1)
    values=[]
    for k in shifts:
        a,b=y[:-k],y[k:]
        use=np.isfinite(a)&np.isfinite(b)
        if use.sum()<10 or np.std(a[use])==0 or np.std(b[use])==0:
            values.append(np.nan)
        else:
            values.append(np.corrcoef(a[use],b[use])[0,1])
    return DT*shifts,values


def plot_row(ax,path,label,color):
    t,x,_=smu_trace(path)
    t=t-t[0]
    x=x-np.median(x[t<1])
    center,mean,rms=window_stats(t,x)
    ok=np.isfinite(mean)
    v=mean[ok]
    ax[0].scatter(t,x,s=2,color=color,alpha=.32,label="原始点")
    ax[0].plot(center,mean,color=color,lw=1,label="窗均值")
    ax[0].axhline(0,color=".65",lw=.65)
    ax[0].legend(loc="best",fontsize=7)
    ax[0].set(title="① 顺序图",xlabel="采集相对时间 (s)",
              ylabel=f"{label}\nΔI (nA)",xlim=(0,t[-1]))
    adjacent=ok[:-1]&ok[1:]
    ax[1].scatter(mean[:-1][adjacent],mean[1:][adjacent],s=9,color=color)
    ax[1].set(title="② 滞后图",xlabel="前窗 (nA)",ylabel="后窗 (nA)")
    ax[2].hist(v,bins="auto",color=color)
    ax[2].set(title="③ 直方图",xlabel="窗均值 (nA)",ylabel="窗数")
    (q,z),(s,b,_)=stats.probplot(v)
    ax[3].scatter(q,z,s=9,color=color)
    ax[3].plot(q,s*q+b,color="#92613d",lw=.8)
    ax[3].set(title="④ 正态概率图",xlabel="理论正态分位数",ylabel="窗均值 (nA)")
    lag,a=acf(mean)
    ax[4].plot(lag,a,color=color,lw=1)
    ax[4].axhline(0,color=".6",lw=.7)
    ax[4].set(title="⑤ 自相关",xlabel="滞后 (s)",ylabel="ACF",ylim=(-1.02,1.02))
    ax[5].plot(center,rms,color=color,lw=1,marker=".",ms=2)
    ax[5].set(title="⑥ 窗内去均值 RMS",xlabel="采集相对时间 (s)",ylabel="nA",
              xlim=(0,t[-1]),ylim=(0,None))
    return len(mean),int(ok.sum()),float(t[-1]),len(t)


def main():
    records=pd.read_csv(OUT/"smu_records.csv")
    cases=[(f"{EMPTY}/{NORTH}",None,"#647e94"),
           (f"{SALT}/0.85m",5,"#1d7580"),(f"{SALT}/1.7m/5kV",5,"#a85a38")]
    fig,axes=plt.subplots(3,6,figsize=(19,7.2),layout="constrained")
    report=[]
    for row,(group,kv,color) in zip(axes,cases):
        d=records[records.group.eq(group) & (records.nominal_kv.isna() if kv is None else records.nominal_kv.eq(kv))]
        rep=d.loc[(d.min_na-d.min_na.median()).abs().idxmin()]
        path=RAW/rep.path
        n,used,duration,points=plot_row(row,path,
            ("空桶·正北" if kv is None else f"盐水 {group.split('/')[1]} · 5 kV")+f"\n{path.stem}",color)
        report.append(dict(path=rep.path,seconds=duration,points=points,complete_windows=n,used_windows=used))
    fig.suptitle("TC1 单通道电流六联图 · 0.2 s 按时间分窗 · 示例记录选自各组最接近负峰中位数的一条")
    fig.supxlabel("首秒电流中位数为零点；不足 5 点的窗留空；最后一段不足一窗不参与分窗统计。各行纵轴独立。")
    fig.savefig(OUT/"single_channel_sixplot.png",dpi=155)
    plt.close(fig)
    pd.DataFrame(report).to_csv(OUT/"single_channel_sixplot_examples.csv",index=False,encoding="utf-8-sig")


if __name__=="__main__":
    main()
