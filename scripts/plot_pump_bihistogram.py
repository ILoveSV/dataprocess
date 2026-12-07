"""Compare same-file STOP and RUN30 in the strongest previously reported band."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from nptdms import TdmsFile
from scipy.signal import periodogram

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis/shape_gallery/pump_stop_run_bihistogram.png"
PATH, = Path("D:/Lab/raw/raw/11.12/2m1").glob("*.tdms")
FS = 400000
RANGES = (((0, 15),), ((40, 45), (65, 70), (92, 100), (120, 130)))

with TdmsFile.open(PATH) as td:
    ch, = (c for g in td.groups() for c in g.channels()
           if c.properties["NI_ChannelName"].endswith("Mod2/ai3"))
    assert np.isclose(ch.properties["wf_increment"]*FS, 1)
    assert ch.properties["unit_string"].lower() == "volts"
    samples = []
    for intervals in RANGES:
        values = []
        for a,b in intervals:
            for t in range(a,b):
                x=ch[t*FS:(t+1)*FS]
                assert len(x)==FS and np.isfinite(x).all()
                f,p=periodogram(x,FS,window="hann",detrend="constant",scaling="density")
                values.append(np.sqrt(np.sum(p[(f>=3998)&(f<=4002)]))*1e6)
        samples.append(np.asarray(values))

plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
fig,ax=plt.subplots(figsize=(10.5,5.5),layout="constrained")
upper=np.ceil(max(map(np.max,samples))/20)*20
bins=np.arange(0,upper+20,20)
for sign, x, color, state in zip((1,-1),samples,("#157583","#b0572c"),("通电停机","30 Hz 运行")):
    ax.hist(x,bins,weights=np.full(len(x),sign*100/len(x)),color=color,alpha=.8,
            edgecolor="white",label=f"{state}：{len(x)} 窗，中位数 {np.median(x):.1f} µV")
    ax.axvline(np.median(x),color=color,ls="--",lw=1.25)
    print(state,len(x),np.min(x),np.median(x),np.max(x))
ax.axhline(0,color="#30343a",lw=1)
ax.yaxis.set_major_formatter(lambda value,_:f"{abs(value):g}%")
ax.set(xlim=(0,upper),xlabel="CH8 在 3998–4002 Hz 的窄带 RMS (µV) · 每窗 1 s",
       ylabel="组内窗口占比（仅绘制方向不同）")
ax.grid(axis="y",alpha=.2)
fig.suptitle("11 月 12 日 · TC2 水泵 2 m | 通电停机 vs 30 Hz 运行",fontsize=16)
ax.set_title("同一份启停记录 · 仅取名义稳态窗口 · 上为停机，下为运行",fontsize=10)
ax.legend(loc="upper right")
fig.savefig(OUT,dpi=160)
