from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from nptdms import TdmsFile

out = Path(__file__).resolve().parent
folder, = Path(r"D:\Lab\raw").glob("TC2-*")
path = next(folder.rglob("20261120150341.193643-1.tdms"))
with TdmsFile.open(path) as td:
    group, = td.groups()
    ch, = [c for c in group.channels()
           if c.properties["NI_ChannelName"].endswith("Mod2/ai3")]
    fs = round(1 / ch.properties["wf_increment"])
    start = fs // 4
    v = ch[start:start+fs] * 1000
assert len(v) == fs and fs == 400000
plt.rcParams["font.family"] = "Microsoft YaHei"
fig, axes = plt.subplots(2, 1, figsize=(10, 5.6), layout="constrained")
fig.suptitle("11/20 TC2  2 m 纯背景 | CH08 | 15:03:41")
for ax, length in zip(axes, (1, 0.5)):
    x = v[:round(fs * length)]
    b = x.reshape(-1, 800)
    t = .25 + (np.arange(len(b)) + .5) * .002
    ax.fill_between(t, b.min(1), b.max(1), color="#b05925", alpha=.3)
    ax.plot(t, b.mean(1), color="#b05925", lw=.8)
    ax.set(xlim=(.25,.25+length), ylabel="mV",
           title=f"{length:g} s 窗 | 峰峰值 {np.ptp(x):.3f} mV")
    ax.ticklabel_format(axis="y", style="plain", useOffset=False)
    ax.grid(alpha=.2)
fig.supxlabel("文件内时间 (s) | 阴影：每 2 ms 最小至最大值；实线：均值")
fig.savefig(out / "battery_ch08_windows.png", dpi=145)
