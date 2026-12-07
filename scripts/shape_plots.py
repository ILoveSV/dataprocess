"""Shared six-panel display for the 0.1 s shape diagnostics."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import signal, stats

DT = .1
plt.rcParams.update({"font.family": "Microsoft YaHei", "axes.unicode_minus": False,
                     "font.size": 9, "axes.grid": True, "grid.alpha": .16})


def draw_row(row, mean, rms, title, color, *, report=True):
    t=(np.arange(len(mean))+.5)*DT
    med=np.median(mean)
    y=mean-med
    row[0].plot(t,y,lw=.75,color=color)
    row[0].set(title="① 顺序图",xlabel="文件内时间 (s)",ylabel=f"{title}\n均值偏移 (mV)")
    row[1].scatter(y[:-1],y[1:],s=6,alpha=.7,color=color)
    row[1].set(title="② 一阶滞后图",xlabel="前一窗 (mV)",ylabel="后一窗 (mV)")
    counts,_,_=row[2].hist(y,bins=35,color=color)
    assert counts.sum()==len(y)
    row[2].set(title="③ 直方图",xlabel="窗均值偏移 (mV)",ylabel="窗数")
    (q,v),(a,b,_)=stats.probplot(y)
    row[3].scatter(q,v,s=6,color=color)
    row[3].plot(q,a*q+b,color="#8c603b",lw=.8)
    row[3].set(title="④ 正态概率图",xlabel="理论正态分位数",ylabel="窗均值偏移 (mV)")
    centered=y-y.mean()
    ac=signal.correlate(centered,centered,method="fft")[len(y)-1:]
    lags=np.arange(1,min(201,len(y)//2+1))
    if ac[0]>0:
        row[4].plot(lags*DT,ac[lags]/ac[0],lw=.9,color=color)
        row[4].scatter([DT],[ac[1]/ac[0]],color="#a45327",s=17,zorder=3)
        row[4].axhline(0,color="gray",lw=.6)
    else:
        row[4].text(.5,.5,"常值序列：ACF 不定义",transform=row[4].transAxes,ha="center")
    row[4].set(title="⑤ ACF",xlabel="滞后时间 (s)",ylabel="自相关")
    row[5].plot(t,rms,lw=.75,color=color)
    row[5].set(title="⑥ 窗内 RMS",xlabel="文件内时间 (s)",ylabel="mV")
    if report:
        print(title, len(y), "windows", "median_mV", round(med,6),
              "mean_offset_range_mV", [round(y.min(),6),round(y.max(),6)],
              "rms_range_mV",[round(rms.min(),6),round(rms.max(),6)])
