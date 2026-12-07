"""Plot an exploratory gallery from three existing experiments."""
from pathlib import Path
import csv
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from nptdms import TdmsFile
from scipy import signal, stats

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis/shape_gallery"
OUT.mkdir(exist_ok=True)
LAB = Path("D:/Lab/raw/raw")
BAT = ROOT / "analysis/battery_20261120"
PUMP = ROOT / "experiments/20261112_pump/cache"
FS = 400000
ZOOM_TANK = "--zoom-tank" in sys.argv
plt.rcParams.update({"font.family": "Microsoft YaHei", "axes.unicode_minus": False,
                     "font.size": 9, "axes.grid": True, "grid.alpha": .17})
C = ["#147883", "#a45424", "#6d5198"]
names = ["水泵 11/12 · TC2 CH1", "电池 11/20 · TC2 CH8（单列）", "水桶 11/17 · TC1 CH1"]


def load_pump(case):
    with np.load(PUMP / case / "features.npz") as z:
        return z["slow_mean"]*1000, z["broadband_rms"]*1000


def load_bat(case):
    with np.load(BAT / f"cache/{case}.npz") as z:
        return z["dc"]*1000, np.hypot(z["rms"], z["slow"])*1000


def tank_raw(path, start, end):
    with TdmsFile.open(path) as file:
        channels = file.groups()[0].channels()
        assert len(channels) == 12 and np.isclose(channels[0].properties["wf_increment"]*FS,1)
        return np.stack([ch[round(start*FS):round(end*FS)] for ch in channels])*1000


with (ROOT / "experiments/202611_tank_e/array_events.csv").open(encoding="utf-8-sig") as f:
    events = [r for r in csv.DictReader(f) if r["filename"].startswith("20261117")]
events = list({r["filename"]:r for r in reversed(events)}.values())
events.sort(key=lambda r:r["filename"])
event = float(events[0]["t_s"])
tank_files = {p.name:p for p in LAB.glob("11.17*/**/*.tdms")}
raw = tank_raw(tank_files[events[0]["filename"]], 0, 6)
blocks = raw.reshape(12, -1, 400)
tank = blocks.mean(2).T, blocks.std(2).T
pump = load_pump("3m1")
battery = load_bat("152806")
bg_battery = load_bat("150341")
data = [(pump,.1,0,(0,25),(36,46)),
        (battery,.1,7,(2,52),(2,52)),
        (tank,.001,0,(event-.10,event+.15),(event-.015,event+.035))]


def save(fig, name, title):
    fig.suptitle(title, fontsize=15)
    fig.savefig(OUT/f"{name}.png",dpi=138)
    plt.close(fig)


def crop(a, dt, bounds):
    start,end = map(lambda t:round(t/dt),bounds)
    return (np.arange(start,min(end,len(a)))+.5)*dt,a[start:end]


def centered(y):
    return y - np.median(y)


def qq(ax,x):
    (q,v),(m,b,_) = stats.probplot(x)
    ax.scatter(q,v,s=5)
    ax.plot(q,m*q+b,color=C[1],lw=1)


fig,axs=plt.subplots(1,3,figsize=(14,4),layout="constrained")
pump_raw=next((LAB/"11.12/3m1").glob("*.tdms"))
bat_raw=next(LAB.parent.glob("TC2-*/**/20261120152806.736137-1.tdms"))
for i,(ax,(path,t0,t1,ch)) in enumerate(zip(axs,[
        (pump_raw,36,36.003,0),(bat_raw,4.5,4.503,7),
        (tank_files[events[0]["filename"]],event-.001,event+.002,0)])):
    with TdmsFile.open(path) as f:
        y=f.groups()[0].channels()[ch][round(t0*FS):round(t1*FS)]*1000
    ax.plot(np.arange(len(y))/FS*1000,y,lw=.8)
    ax.ticklabel_format(axis="y",style="plain",useOffset=False)
    ax.set(title=f"{names[i]} · {t0:.4f} s 起",xlabel="相对窗口起点 (ms)",ylabel="原始电压 (mV)")
save(fig,"00_raw","短时原始波形 | 各取 3 ms，未经平均或滤波")


fig,axs=plt.subplots(3,4,figsize=(15,8),layout="constrained")
for i,((series,dt,ch,lim,_),row) in enumerate(zip(data,axs)):
    t,y=crop(series[0][:,ch],dt,lim)
    y=centered(y)
    row[0].plot(t,y,lw=.8);row[0].set(xlabel="文件内时间 (s)",ylabel=names[i]+"\nmV",title=f"顺序图 · {dt:g} s 均值")
    row[1].scatter(y[:-1],y[1:],s=5);row[1].set(xlabel="前窗 (mV)",ylabel="后窗 (mV)",title="一阶滞后图")
    row[2].hist(y,bins=30);row[2].set(xlabel="mV",title="直方图")
    qq(row[3],y);row[3].set(xlabel="理论正态分位数",ylabel="mV",title="正态概率图")
save(fig,"01_four","四联图 | 各段单独减中位数，仅为显示偏移")

with TdmsFile.open(tank_files[events[0]["filename"]]) as f:
    x=f.groups()[0].channels()[0][:]*1000
n=x.size//400
b=x[:n*400].reshape(n,400)
m,s=b.mean(axis=1),b.std(axis=1)
shape_data = [(series[0][:,ch],series[1][:,ch],dt,lim) for series,dt,ch,lim,_ in data[:2]]
tank_shape_n = FS // 10
tank_shape = x[:(len(x)//tank_shape_n)*tank_shape_n].reshape(-1,tank_shape_n)
shape_data.append((tank_shape.mean(axis=1),tank_shape.std(axis=1),.1,(0,len(x)/FS)))

fig,axs=plt.subplots(3,6,figsize=(21,8.6),layout="constrained")
for i,((mean,rms,dt,lim),row) in enumerate(zip(shape_data,axs)):
    t,y=crop(mean,dt,lim)
    y=centered(y)
    row[0].plot(t,y,lw=.8)
    row[0].set(xlabel="文件内时间 (s)",ylabel=names[i]+"\nmV",title=f"① 顺序图 · {dt:g} s 均值")
    zoom = ZOOM_TANK and i==2
    event_window=(t-dt/2<=event)&(event<t+dt/2) if zoom else np.zeros(len(t),dtype=bool)
    # Mask pairs on the original grid so the omitted window never creates a new neighbor.
    pair_ok=~(event_window[:-1]|event_window[1:])
    row[1].scatter(y[:-1][pair_ok],y[1:][pair_ok],s=5,alpha=.75 if i==2 else 1)
    row[1].set(xlabel="前窗 (mV)",ylabel="后窗 (mV)",title=f"② 滞后图 · 间隔 {dt:g} s")
    row[2].hist(y[~event_window],bins=30)
    row[2].set(xlabel="mV",title="③ 直方图 · 不显示尖峰窗" if zoom else "③ 直方图")
    if zoom:
        row[1].set_title(f"② 滞后图 · 省略尖峰配对（{pair_ok.sum()} 对）")
        row[2].set_ylabel("窗数")
        print("TANK histogram windows",sum(~event_window),"lag pairs",sum(pair_ok))
    qq(row[3],y)
    row[3].set(xlabel="理论正态分位数",ylabel="mV",title="④ 正态概率图")
    u=y-y.mean()
    ac=signal.correlate(u,u,method="fft")[len(y)-1:]
    ac/=ac[0]
    lag=np.arange(len(y))*dt
    good=(lag>0)&(lag<=[8,24,5][i])
    row[4].plot(lag[good],ac[good],lw=1)
    row[4].scatter(lag[1],ac[1],color=C[1],s=22,zorder=3,label="滞后 1 窗")
    row[4].axhline(0,color="gray",lw=.7)
    row[4].set(xlabel="滞后 (s)",ylabel="自相关",
               title="⑤ ACF · 同一序列，多档间隔")
    row[4].legend(loc="lower right")
    rt,rv=crop(rms,dt,lim)
    assert np.array_equal(rt,t)
    if zoom:
        remaining=rv[~event_window]
        lo,hi=remaining.min(),remaining.max()
        pad=(hi-lo)*.16
        row[5].plot(rt,np.where(event_window,np.nan,rv),lw=.7,color=C[0])
        row[5].set_ylim(lo-pad,hi+pad)
        for val in (lo,hi):
            row[5].axhline(val,color="gray",ls=":",lw=.7)
        row[5].axvspan(3,3.1,color=C[1],alpha=.18)
        row[5].text(.98,.96,f"其余窗：{lo:.3f}–{hi:.3f} mV",
                    transform=row[5].transAxes,ha="right",va="top",fontsize=9)
        print("TANK display RMS bounds",lo,hi,"windows",len(remaining))
    else:
        row[5].plot(rt,rv,lw=.7,color=C[0])
    row[5].set(title=f"⑥ 窗内 RMS · {dt:g} s 窗",xlabel="文件内时间 (s)",ylabel="mV")
    for a in (row[0],row[5]):
        a.set_xlim(lim)
    if zoom:
        # Use display scales only; distribution and ACF still use the unwarped values.
        row[0].set_yscale("symlog",linthresh=.2)
        row[0].set_ylabel(names[i]+"\nmV · 对称对数轴")
        row[5].set_title("⑥ 窗内 RMS · 尖峰窗仅作标记")
    if i==2:
        for a in (row[0],row[5]):
            a.axvline(event,color=C[1],ls="--",lw=.7)
note = ("水塔滞后图、直方图和 RMS 省略尖峰窗的贡献；其他列保留。"
        if ZOOM_TANK else "各面板独立自动缩放，所有有效窗均保留。")
fig.supxlabel(f"统一 0.1 s 窗。{note}",fontsize=9)
save(fig,"01_preprocess_six_zoom" if ZOOM_TANK else "01_preprocess_six",
     "前处理数据形态 | 四联图 ＋ ACF ＋ 窗内 RMS")

k=int(np.floor(event*1000))
ref=float(np.median(m[:1000]))
time=(np.arange(n)+.5)*.001
fig,axs=plt.subplots(2,2,figsize=(12,7),layout="constrained")
for ax,arr,label in [(axs[0,0],m-ref,"1 ms 窗均值减事前基线"),(axs[0,1],s,"1 ms 窗内 RMS")]:
    ax.plot(time,arr,lw=.7)
    ax.axvline(event,color=C[1],ls="--",lw=.9)
    ax.set(xlabel="文件内时间 (s)",ylabel="mV",title=f"整条记录 · {label}")
a0,a1=(k-2)*400,(k+3)*400
zoom=x[a0:a1]-ref
t0=np.arange(a0,a1)/FS*1000-k
axs[1,0].plot(t0,zoom,lw=.8)
axs[1,0].axvspan(0,1,color=C[1],alpha=.17,label="尖峰所在 1 ms 窗")
axs[1,0].set(xlabel=f"相对 {k/1000:.3f} s (ms)",ylabel="mV",
             title="原始采样 · 400 kSa/s，未分窗平均")
axs[1,0].legend()
view=(time>1)&(time<3)
axs[1,1].plot(time[view],s[view],lw=.7)
axs[1,1].set(xlabel="文件内时间 (s)",ylabel="mV",title="事件前局部放大 · 1 ms 窗内 RMS")
save(fig,"02_tank_recheck","11/17 TC1 水桶 15 kV · CH1 | 原始波形、全记录与背景细节")
print("TANK",events[0]["filename"],"duration",len(x)/FS,"window_start_s",k/1000,
      "baseline_mV",ref,"pre_event_rms_median_mV",np.median(s[view]),
      "window_mean_shift_mV",m[k]-ref,"window_rms_mV",s[k],
      "window_min_rel_mV",b[k].min()-ref,"window_max_rel_mV",b[k].max()-ref,
      "min_time_s",(k*400+np.argmin(b[k]))/FS,
      "max_rms_slot",int(np.argmax(s)) )

fig,axs=plt.subplots(3,2,figsize=(13,8),layout="constrained")
for i,((series,dt,ch,lim,_),row) in enumerate(zip(data,axs)):
    for j,(arr,label) in enumerate(zip(series,["窗均值偏移","窗内 RMS"])):
        t,y=crop(arr[:,ch],dt,lim if i==2 else (0,len(arr)*dt))
        row[j].plot(t,centered(y) if j==0 else y,lw=.8)
        row[j].set(xlabel="文件内时间 (s)",ylabel=names[i]+"\nmV",title=f"{label} · {dt:g} s 窗")
        for mark in ([25,50,90] if i==0 else [event] if i==2 else []):
            row[j].axvline(mark,color="gray",ls="--",lw=.8)
save(fig,"02_windows","分窗均值与离散度 | 水泵虚线为名义命令，水桶虚线为波形候选")

fig,axs=plt.subplots(1,3,figsize=(14,4),layout="constrained")
for i,((series,dt,ch,_,bounds),ax) in enumerate(zip(data,axs)):
    _,y=crop(series[0][:,ch],dt,bounds)
    for x,label in [(y-y.mean(),"仅减均值"),(signal.detrend(y),"另作线性去趋势")]:
        ac=signal.correlate(x,x,method="fft")[len(x)-1:]
        lag=np.arange(len(x))*dt
        good=lag<=min(len(x)*dt/2,[5,24,.02][i])
        ax.plot(lag[good],ac[good]/ac[0],label=label)
    ax.set(title=names[i],xlabel="滞后 (s)",ylabel="自相关");ax.legend()
save(fig,"03_acf","多滞后自相关 | 水桶仅用于观察单次瞬态的时间尺度")

pairs=[(pump[1][50:150,0],pump[1][360:460,0],"停机 vs 50 Hz · 0.1 s RMS"),
       (bg_battery[0][20:520,7],battery[0][20:520,7],"纯背景 vs 循环 · 0.1 s 均值"),
       (tank[1][round(event*1000)-60:round(event*1000)-20,0],
        tank[1][round(event*1000)-10:round(event*1000)+30,0],"事前 vs 事件附近 · 1 ms RMS")]
fig,axs=plt.subplots(3,2,figsize=(12,8),layout="constrained")
for i,((x,y,label),row) in enumerate(zip(pairs,axs)):
    bins=np.histogram_bin_edges(np.r_[x,y],bins=36)
    row[0].hist(x,bins=bins,weights=np.ones(len(x))/len(x),color=C[0],label="参照")
    row[0].hist(y,bins=bins,weights=-np.ones(len(y))/len(y),color=C[1],label="对照")
    row[0].set(title=label,xlabel="mV",ylabel="向上：参照；向下：对照");row[0].legend()
    q=np.linspace(.01,.99,99)
    row[1].scatter(np.quantile(x,q),np.quantile(y,q),s=7)
    lo,hi=np.min([x.min(),y.min()]),np.max([x.max(),y.max()])
    row[1].plot([lo,hi],[lo,hi],"--",color="gray")
    row[1].set(title=names[i]+" · 两样本 Q–Q",xlabel="参照分位数 (mV)",ylabel="对照分位数 (mV)")
save(fig,"04_distributions","双直方图与两样本 Q–Q | 同文件的窗口不是独立重测")

fig,axs=plt.subplots(1,3,figsize=(15,4.3),layout="constrained")
for d,mark in [(2,15),(3,25),(4,15)]:
    z=load_pump(f"{d}m1")[1][:,0]
    t,y=crop(z,.1,(mark-5,mark+14))
    axs[0].plot(t-mark,y,label=f"{d} m")
axs[0].set(xlabel="相对名义 RUN50 命令 (s)",ylabel="0.1 s RMS (mV)",title="水泵 · 三个距离首次启动");axs[0].legend()
with (BAT/"ch8_edges.csv").open(encoding="utf-8-sig") as f:
    edges=[float(r["time_s"]) for r in csv.DictReader(f) if r["tag"]=="152806" and float(r["delta_mv"])<0]
for mark in edges[:-1]:
    t,y=crop(battery[0][:,7],.1,(mark-.5,mark+9.5))
    axs[1].plot(t-mark,y-np.median(y[:5]),lw=.9)
axs[1].set(xlabel="相对 CH8 下跳候选 (s)",ylabel="相对边沿前电压 (mV)",title="电池 · 5 轮周期叠图")
for r in events[:5]:
    mark=float(r["t_s"])
    x=tank_raw(tank_files[r["filename"]],mark-.004,mark+.006)[0]
    axs[2].plot(np.arange(len(x))/FS*1000-4,x-np.median(x[:400]),lw=.7,alpha=.65)
axs[2].set(xlabel="相对已有波形候选 (ms)",ylabel="原速电压偏移 (mV)",title="水桶 · 5 份记录事件叠图（非周期）")
for ax in axs: ax.axvline(0,color="gray",ls="--")
save(fig,"05_alignment","周期／事件对齐 | 名义操作与信号自对齐均不是独立触发真值")

fig,axs=plt.subplots(3,1,figsize=(12,8),layout="constrained")
for i,((series,dt,ch,lim,_),ax) in enumerate(zip(data,axs)):
    if i==0: lim=(10,105)
    t,y=crop(series[0],dt,lim)
    base = [pump[0][50:150],bg_battery[0][20:120],tank[0][:1000]][i]
    im=ax.imshow((y-np.median(base,axis=0)).T,aspect="auto",origin="lower",
                 extent=(t[0]-dt/2,t[-1]+dt/2,.5,12.5),cmap="coolwarm",interpolation="nearest",
                 norm=matplotlib.colors.SymLogNorm(linthresh=[.05,.05,1][i]))
    ax.set(title=names[i].split(" CH")[0],xlabel="文件内时间 (s)",ylabel="通道编号",yticks=[1,4,8,12])
    fig.colorbar(im,ax=ax,label="相对参考电压 (mV)，对称对数色标")
save(fig,"06_heatmap","同步通道 × 时间图 | 通道编号不代表已校准的空间位置")

fig,axs=plt.subplots(1,3,figsize=(14,4),layout="constrained")
for d,mark in [(2,15),(3,25),(4,15)]:
    z=load_pump(f"{d}m1")[1][:,0]
    axs[0].plot([d,d],[np.median(z[50:100]), np.median(z[(mark+11)*10:(mark+14)*10])],color="gray")
    for j,v in enumerate([np.median(z[50:100]),np.median(z[(mark+11)*10:(mark+14)*10])]):
        axs[0].scatter(d,v,color=C[j],label=["停机","50 Hz 名义稳态"][j] if d==2 else None)
axs[0].set(title="水泵 · 按距离分块",xlabel="距离 (m)",ylabel="0.1 s RMS 中位数 (mV)");axs[0].legend()
for i,(tag,ba,cy) in enumerate([("151237",(5,35),(65,95)),("154256",(48,78),(4,34))],1):
    y=load_bat(tag)[0][:,7]
    v=[np.std(crop(y,.1,s)[1]) for s in (ba,cy)]
    axs[1].plot([i,i],v,color="gray")
    for j,x in enumerate(v): axs[1].scatter(i,x,color=C[j],label=["背景","循环"][j] if i==1 else None)
axs[1].set(title="电池 · 两份混合记录",xticks=[1,2],xticklabels=["背景→循环","循环→背景"],ylabel="0.1 s 均值的标准差 (mV)");axs[1].legend()
for i,r in enumerate(events[:5],1):
    mark=float(r["t_s"])
    x=tank_raw(tank_files[r["filename"]],mark-.024,mark+.008)[0]
    v=[np.ptp(x[:3200]),np.ptp(x[-3200:])]
    axs[2].plot([i,i],v,color="gray")
    for j,y in enumerate(v): axs[2].scatter(i,y,color=C[j],label=["事前","事件窗"][j] if i==1 else None)
axs[2].set(title="水桶 · 按记录分块（已选事件）",xlabel="记录编号",ylabel="等长 8 ms 原速峰峰值 (mV)",yscale="log");axs[2].legend()
save(fig,"07_block","分块图 | 每根连线只连接同一块；不作显著性检验")

fig,axs=plt.subplots(3,3,figsize=(14,8),layout="constrained")
for i,(row,values) in enumerate(zip(axs,[(pump[0][:,0],.1,None),
                                        (battery[0][:,7],.1,.1),
                                        (raw[0,round((event-.004)*FS):round((event+.006)*FS)],1/FS,None)])):
    y,dt,f0=values
    f,p=signal.periodogram(y,1/dt,window="hann",detrend="linear")
    row[0].semilogy(f[1:],np.maximum(p[1:],1e-30),lw=.9)
    row[0].set(title=names[i]+(" · 事件窗" if i==2 else " · 全段示意"),xlabel="频率 (Hz)",ylabel="PSD (mV²/Hz)")
    if f0 is None:
        for ax in row[1:]:
            ax.text(.5,.5,"未指定已知窄带候选\n不强行复解调",ha="center",va="center",transform=ax.transAxes)
            ax.axis("off")
        continue
    tt=np.arange(len(y))*dt
    z=2*signal.sosfiltfilt(signal.butter(3,.035,fs=1/dt,output="sos"),
                           signal.detrend(y)*np.exp(-2j*np.pi*f0*tt))
    good=(tt>=10)&(tt<=tt[-1]-10)&(np.abs(z)>.5)
    row[1].plot(tt,np.where(good,np.abs(z),np.nan))
    row[2].plot(tt,np.where(good,np.angle(z),np.nan))
    row[1].set(title="0.1 Hz 复解调幅度",xlabel="时间 (s)",ylabel="mV")
    row[2].set(title="0.1 Hz 复解调相位（文件起点为参考）",xlabel="时间 (s)",ylabel="rad")
save(fig,"08_spectrum_demod","频谱与复解调示意 | 仅电池给定 0.1 Hz；相位不等于操作相位")

for i,(series,dt,ch,bounds,_) in enumerate(data):
    if i==0: bounds=(35,48)
    t,y=crop(series[0][:,ch],dt,bounds)
    y=centered(y)
    fit=np.polyval(np.polyfit(t,y,1),t)
    models=["线性趋势示例：名义 50 Hz 稳态","常数＋趋势＋0.1 Hz 正余弦","线性趋势反例：包含瞬态"]
    if i==1:
        X=np.column_stack([np.ones_like(t),t,np.sin(2*np.pi*.1*t),np.cos(2*np.pi*.1*t)])
        fit=X@np.linalg.lstsq(X,y,rcond=None)[0]
    r=y-fit
    fig,axes=plt.subplots(2,3,figsize=(12,6),layout="constrained")
    a,b,c,d,e,f=axes.flat
    a.plot(t,y,label="观测");a.plot(t,fit,label="拟合");a.legend();a.set(xlabel="时间 (s)",title="观测与拟合")
    b.plot(t,r);b.set(xlabel="时间 (s)",title="残差对时间")
    c.scatter(fit,r,s=6);c.set(xlabel="拟合值 (mV)",title="残差对拟合值")
    d.scatter(r[:-1],r[1:],s=6);d.set(xlabel="前一残差 (mV)",title="残差滞后图")
    e.hist(r,bins=30);e.set(xlabel="残差 (mV)",ylabel="计数",title="残差直方图")
    qq(f,r);f.set(xlabel="理论正态分位数",title="残差正态概率图")
    for ax in (a,b,c,d,f): ax.set_ylabel("mV")
    save(fig,f"09_model_{i+1}",f"六联图 | {names[i]} · {models[i]}")
