"""Four exploratory examples using labelled TC2 pump recordings."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft, signal

ROOT = Path(__file__).resolve().parents[1]
RAW = Path("D:/Lab/raw/raw")
OUT = ROOT / "analysis/shape_gallery"
OUT.mkdir(exist_ok=True)
FS = 400000
WINDOW = signal.windows.hann(FS, sym=False)
# One-sided PSD times the 1 Hz bin width (the FFT uses a 1 s window).
SCALE = 2 / (FS * (WINDOW @ WINDOW))
COLORS = ["#157580", "#b05a29", "#6650a0"]
FEATURE = "CH8 3998–4002 Hz 窄带 RMS (µV)"
plt.rcParams.update({"font.family": "Microsoft YaHei", "axes.unicode_minus": False,
                     "axes.grid": True, "grid.alpha": .2})


def record(day, folder):
    path, = (RAW / day / folder).glob("*.tdms")
    return path


def power_at(path, start, seconds):
    with TdmsFile.open(path) as td:
        ch, = (c for g in td.groups() for c in g.channels()
               if c.properties["NI_ChannelName"].endswith("1B5105DMod2/ai3"))
        assert np.isclose(ch.properties["wf_increment"] * FS, 1)
        assert ch.properties["unit_string"].lower() == "volts"
        x = ch[start*FS:(start+seconds)*FS].reshape(seconds, FS)
    assert np.isfinite(x).all()
    z = fft.rfft((x-x.mean(axis=1, keepdims=True))*WINDOW, axis=1)
    return SCALE*np.sum(np.abs(z[:,3998:4003])**2, axis=1)


def draw(fig, key, title, note):
    fig.suptitle(title, fontsize=15)
    fig.supxlabel(note, fontsize=9)
    fig.savefig(OUT/f"pump_compare_{key}.png", dpi=150)
    plt.close(fig)


rows = []
for day in ("11.11","11.12"):
    for d in (2,3,4):
        folder=str(d) if day=="11.11" else f"{d}m1"
        s50,s30 = (35,65) if day=="11.11" else {2:(25,40),3:(35,60),4:(25,100)}[d]
        for hz,start in ((30,s30),(50,s50)):
            path=record(day,folder)
            p=power_at(path,start,5)
            rows.append((day,d,folder,hz,start,np.sqrt(p.mean())*1e6,path.name))
path=record("11.11","2-2")
p=power_at(path,35,5)
rows.append(("11.11",2,"2-2",50,35,np.sqrt(p.mean())*1e6,path.name))
d = pd.DataFrame(rows,columns=["day","distance_m","folder","nominal_hz","start_s","band_rms_uv","filename"])
d.to_csv(OUT/"pump_compare_run_points.csv",index=False,encoding="utf-8-sig")

fig,ax=plt.subplots(figsize=(7.8,5.1),layout="constrained")
boxdata=[d.loc[d.distance_m.eq(2)&d.nominal_hz.eq(hz),"band_rms_uv"].to_numpy() for hz in (30,50)]
boxes=ax.boxplot(boxdata,positions=[1,2],whis=(0,100),patch_artist=True,widths=.42,
                 medianprops={"color":"#252b34"},showfliers=False)
for i,(box,points) in enumerate(zip(boxes["boxes"],boxdata)):
    box.set_facecolor(COLORS[i]); box.set_alpha(.23)
    ax.scatter(np.linspace(-.06,.06,len(points))+i+1,points,s=42,color=COLORS[i],zorder=4)
ax.set(xticks=[1,2],xticklabels=[f"{hz} Hz · n={len(y)}" for hz,y in zip((30,50),boxdata)],
       ylabel=FEATURE,xlim=(.5,2.5))
draw(fig,"01_box","箱线图 | 2 m · 名义 30 Hz 与 50 Hz",
     "每点＝一份独立采集在该状态的一个 5 s 读数；部分文件贡献两组各一值。箱仅作小样本示意。")

fig,(a,b)=plt.subplots(1,2,figsize=(11,4.8),layout="constrained")
bg_rows=[]
for dist in (2,3,4):
    r=[]
    for i,folder in enumerate((f"back{dist}",f"{dist}m1")):
        path=record("11.12",folder)
        power=power_at(path,5,10)
        value=np.sqrt(power.mean())*1e6
        within=np.std(np.sqrt(power)*1e6,ddof=1)
        r.append(value)
        a.scatter(dist+(-.09 if not i else .09),within,color=COLORS[i],s=42,
                  label=("专门停机记录","启停记录的前段")[i] if dist==2 else None)
        bg_rows.append((dist,folder,path.name,value,within))
    b.scatter(dist,np.std(r,ddof=1),color=COLORS[2],s=45)
    b.annotate(f"{np.std(r,ddof=1):.2f}",(dist,np.std(r,ddof=1)),xytext=(5,4),
               textcoords="offset points",fontsize=9)
a.set(title="文件内：10 个 1 s 窗的标准差",ylabel="1 s 窄带 RMS 的标准差 (µV)")
b.set(title="文件间：两个 10 s 读数的标准差",ylabel="10 s 窄带 RMS 的标准差 (µV)")
for ax in (a,b):
    ax.set(xlim=(1.7,4.3),xticks=[2,3,4],xlabel="距离 (m)")
    ax.set_ylim(bottom=0)
a.legend(fontsize=9)
bg=pd.DataFrame(bg_rows,columns=["distance_m","folder","filename","band_rms_uv","within_sd_uv"])
bg.to_csv(OUT/"pump_compare_stop_points.csv",index=False,encoding="utf-8-sig")
draw(fig,"02_sd","标准差图 | 11/12 通电停机 · CH8 约 4 kHz",
     "两份独立文件都取 5–15 s；右图每个点仅 n=2。左、右统计层级不同，纵轴分别缩放。")

f = pd.read_csv(ROOT/"analysis/pump_background_handbook_pilot/file_readings_mV.csv")
f = f[(f.day=="05-12") & (f.channel==1) & f.eligible].copy()
assert f.groupby("distance_m").size().to_dict()=={2:39,3:39,5:39}
f["W"]*=1000
keys=["M","A","W"]
labs=["M 均值 (mV)","A 去均值 RMS (mV)","W 窗内 RMS 的标准差 (µV)"]
fig,axs=plt.subplots(3,3,figsize=(10,8),layout="constrained")
for i in range(3):
    for j in range(3):
        ax=axs[i,j]
        if j>i:
            ax.axis("off")
            if (i,j)==(0,2):
                for dist,c in zip((2,3,5),COLORS):
                    ax.scatter([],[],label=f"{dist} m · 39 个分卷",color=c)
                ax.legend(loc="center",frameon=False)
            continue
        for (_,g),c in zip(f.groupby("distance_m"),COLORS):
            x=g[keys[j]]
            if i==j:
                ax.hist(x,bins=np.histogram_bin_edges(f[keys[j]],bins=18),
                        histtype="step",lw=1.6,color=c)
            else:
                ax.scatter(x,g[keys[i]],s=14,alpha=.65,color=c)
        ax.ticklabel_format(style="plain",useOffset=False)
        if i==2: ax.set_xlabel(labs[j])
        if j==0: ax.set_ylabel("分卷数" if i==0 else labs[i])
        if i==j: ax.set_title(labs[i],fontsize=10)
draw(fig,"03_matrix","散点图矩阵 | 5/12 停机背景 · TC2 CH1",
     "每点＝一个 2.7 s 等长分卷；每个距离的 39 个分卷来自一次连续采集，不是 39 次重测。")

fig,axs=plt.subplots(1,3,figsize=(11,4.3),sharey=True,layout="constrained")
for ax,(dist,grp) in zip(axs,d[d.folder.ne("2-2")].groupby("distance_m")):
    differences = []
    for (day,g),c in zip(grp.groupby("day"),COLORS):
        g=g.sort_values("nominal_hz")
        ax.plot(g.nominal_hz,g.band_rms_uv,marker="o",lw=1.5,color=c,label=day.replace(".","/"))
        differences.append(float(g.band_rms_uv.iloc[0]-g.band_rms_uv.iloc[1]))
    for i,delta in enumerate(differences):
        ax.text(.39 if dist == 2 else .06,.93-i*.09,f"11/{11+i}：{delta:+.1f} µV",color=COLORS[i],
                transform=ax.transAxes,fontsize=9)
    ax.set(title=f"{dist} m",xticks=[30,50],xlabel="名义运行频率 (Hz)",xlim=(27,53),ylim=(0,None))
axs[0].set_ylabel(FEATURE)
axs[-1].legend()
draw(fig,"04_condition","条件图 | 按距离比较同一文件内的 30 Hz 与 50 Hz",
     "共 6 份配对文件，每种状态各取 5 s。标注为 30 Hz 减 50 Hz；所有面板共用纵轴。")
print(d.to_string(index=False))
print(bg.to_string(index=False))
