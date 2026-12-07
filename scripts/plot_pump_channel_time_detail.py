"""Compare DC and broadband RMS changes across synchronized pump channels."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

root = Path(__file__).resolve().parents[1]
src = root / "experiments/20261112_pump"
dt = .1
with np.load(src / "cache/3m1/features.npz") as z:
    arrays = [z[k].astype(float)*1000 for k in ("slow_mean", "broadband_rms")]
with (src / "state_intervals.csv").open(encoding="utf-8-sig") as f:
    intervals = [(float(r["start_s"]),float(r["end_s"]),r["state"])
                 for r in csv.DictReader(f) if r["case"]=="3m1"]
t = (np.arange(len(arrays[0]))+.5)*dt
end = len(t)*dt
main = [i for i in range(12) if i not in (7,10)]
labels = {"STOP":("停机","#c8deda"),"RUN50":("50 Hz","#cedaef"),
          "RUN30":("30 Hz","#f1d8c1"),"TRANSITION":("过渡","#ededed")}
plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
fig, ax = plt.subplots(4,2,figsize=(15,8.8),sharex=True,layout="constrained",
                       height_ratios=[.38,4,1.12,1.12])
for col,a in enumerate(arrays):
    ref = np.median(a[(t>=5)&(t<15)],axis=0)
    d = a-ref
    strip,hm,*lines = ax[:,col]
    for a0,b0,state in intervals:
        b0=min(b0,end)
        label,color=labels[state]
        strip.axvspan(a0,b0,color=color,lw=0)
        strip.text((a0+b0)/2,.5,label,ha="center",va="center",fontsize=9)
        if a0:
            for panel in (hm,*lines):
                panel.axvline(a0,color="#383c42",ls=":",lw=.7,alpha=.65)
        if state=="TRANSITION":
            for panel in lines:
                panel.axvspan(a0,b0,color=color,lw=0,zorder=0)
    strip.set_ylim(0,1)
    strip.set_axis_off()
    strip.set_title(("A  窗均值变化","B  窗内宽带 RMS 变化")[col],fontsize=13,loc="left")
    vals=d[:,main].T*1000
    span=np.ceil(np.quantile(np.abs(vals),.995))
    h=hm.imshow(vals,aspect="auto",interpolation="nearest",origin="upper",
                extent=(0,end,len(main)+.5,.5), cmap="RdBu_r",vmin=-span,vmax=span)
    hm.set(yticks=np.arange(len(main))+1,yticklabels=[f"CH{i+1:02d}" for i in main])
    cb=fig.colorbar(h,ax=hm,extend="both",fraction=.035,pad=.018)
    cb.set_label("相对停机参考 (µV)")
    for panel,j in zip(lines,(7,10)):
        panel.plot(t,d[:,j],color="#1e6b74" if j==7 else "#825038",lw=.78)
        panel.axhline(0,color="gray",lw=.6)
        panel.set_ylabel(f"CH{j+1}\nΔ (mV)",fontsize=9)
        panel.set_title(f"单列 · 停机参考 {ref[j]:.3f} mV",fontsize=9,loc="left")
        panel.grid(axis="y",alpha=.2)
    lines[-1].set(xlabel="文件内时间 (s)",xlim=(0,end),xticks=np.arange(0,121,10))
    print("mean" if col==0 else "rms", "limit_uV",span, "extreme_share",np.mean(abs(vals)>span))
fig.suptitle("TC2 水泵 3 m · 11 月 12 日 | 通道 × 时间 · 每 0.1 s 一列",fontsize=17)
fig.supxlabel("每路参照：同文件 5–15 s 通电停机中位数  |  状态条：名义标签  |  超出色标范围的值显示为端色",fontsize=10)
fig.savefig(root/"analysis/shape_gallery/pump_channel_time_detail.png",dpi=150)
