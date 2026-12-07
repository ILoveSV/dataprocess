from datetime import datetime, timedelta
from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np

out = Path(__file__).resolve().parent
cache = out.parent / "battery_20261120" / "cache"
files = sorted(cache.glob("*.npz"))
assert len(files) == 13
plt.rcParams["font.family"] = "Microsoft YaHei"
fig, ax = plt.subplots(figsize=(13,5),layout="constrained")
for i,p in enumerate(files,1):
    with np.load(p) as z:
        x = z["dc"][:,7]*1000
    start = datetime.strptime("20261120"+p.stem,"%Y%m%d%H%M%S")
    times = [start+timedelta(seconds=.05+j*.1) for j in range(len(x))]
    pure = i <= 2
    c = "#087b81" if pure else "#4a61a4"
    ax.plot(times,x,color=c,lw=.8,alpha=.65,
            label=("纯背景" if pure else "循环或混合记录") if i in (1,3) else None)
    if i not in (3,13):
        width = 50 if pure else 101
        for j in range(0,len(x)-width+1,width):
            ax.scatter(times[j+width//2],x[j:j+width].mean(),color=c,s=15,zorder=3,
                       label="非重叠区间均值（背景 5 s，循环约 10.1 s）" if i==1 and j==0 else None)
    ax.annotate(str(i),(times[len(x)//2],x.max()),xytext=(0,4),textcoords="offset points",ha="center",fontsize=8)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
ax.set(xlabel="采集时钟（文件间空白未采集）",ylabel="CH8 电压 (mV)",
       title="11 月 20 日 TC2 电池标定 | CH8 全部 13 份记录（每 0.1 s 平均电压）")
ax.grid(alpha=.2)
ax.legend(loc="upper right")
fig.savefig(out/"ch8_day.png",dpi=150)
