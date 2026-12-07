"""Plot raw voltage distributions with shared histogram bins."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from nptdms import TdmsFile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis/shape_gallery/pump_voltage_bihistogram.png"
PATH, = Path("D:/Lab/raw/raw/11.12/2m1").glob("*.tdms")
FS = 400000
REGIONS = [((0, 15),), ((40, 45), (65, 70), (92, 100), (120, 130))]
with TdmsFile.open(PATH) as td:
    ch, = (c for g in td.groups() for c in g.channels()
           if c.properties["NI_ChannelName"].endswith("Mod2/ai3"))
    assert np.isclose(ch.properties["wf_increment"] * FS, 1)
    assert ch.properties["unit_string"].lower() == "volts"
    samples = [np.concatenate([ch[a*FS:b*FS] for a,b in intervals])*1000
               for intervals in REGIONS]
    assert all(np.isfinite(x).all() for x in samples)

lo = min(x.min() for x in samples)
hi = max(x.max() for x in samples)
bins = np.linspace(lo, hi, 131)
plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
fig, ax = plt.subplots(figsize=(10.5,5.5),layout="constrained")
for x,sign,color,label in zip(samples,(1,-1),("#157583","#b0572c"),("通电停机","30 Hz 运行")):
    counts,_=np.histogram(x,bins)
    assert counts.sum()==len(x)
    med=np.median(x)
    ax.stairs(sign*100*counts/len(x),bins,fill=True,color=color,alpha=.72,
              label=f"{label}：{len(x)/1e6:g} 百万点，中位数 {med:.2f} mV")
    ax.axvline(med,color=color,ls="--")
    print(label,len(x),np.quantile(x,[0,.01,.25,.5,.75,.99,1]))
ax.axhline(0,color="#30343a",lw=1)
ax.yaxis.set_major_formatter(lambda value,_:f"{abs(value):g}%")
ax.ticklabel_format(axis="x",style="plain",useOffset=False)
ax.set(xlabel="CH8 原始采样电压 (mV)",ylabel="组内采样点占比",xlim=(lo,hi))
ax.grid(axis="y",alpha=.2)
fig.suptitle("11 月 12 日 TC2 水泵 2 m | 原始电压双直方图",fontsize=16)
ax.set_title("上：通电停机 0–15 s   |   下：30 Hz 名义稳态，共 28 s",fontsize=11)
ax.legend(loc="upper right")
fig.savefig(OUT,dpi=150)
