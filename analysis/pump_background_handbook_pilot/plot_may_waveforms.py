from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
import numpy as np
from nptdms import TdmsFile

OUT = Path(__file__).resolve().parent
RAW = Path(r"D:\Lab\raw\raw\26.5.12")
FS = 400000
START = FS // 4
SHORT = "--short" in sys.argv
N = 3 * FS // 10 if SHORT else 2 * FS
BIN = 80 if SHORT else 800
plt.rcParams.update({"font.family": "Microsoft YaHei", "axes.unicode_minus": False})

if "--battery" in sys.argv:
    folder = RAW.parents[1] / "TC2-\u7535\u6c60\u7535\u6e90\u6807\u5b9a" / "403\u80cc\u666f2m"
    cases = [(p, f"11/20  TC2 \u7535\u6c60\u6807\u5b9a\u7eaf\u80cc\u666f  |  2 m  |  #{i}", f"battery_waveforms_{i}", {8})
             for i, p in enumerate(sorted(folder.glob("*.tdms")), 1)]
    assert len(cases) == 2
else:
    cases = [(next((RAW / f"{d}m0hz").glob("*-1.tdms")),
              f"5/12  TC2 通电停机背景  |  {d} m", f"may_waveforms_{d}m",
              {5, 9} if d == 5 else {5}) for d in (2, 3, 5)]

for path, title, stem, suspect in cases:
    td = TdmsFile.open(path)
    group, = td.groups()
    channels = group.channels()
    assert len(channels) == 12
    fig, axes = plt.subplots(6, 2, sharex=True, figsize=(13, 12), layout="constrained")
    fig.suptitle(f"{title}\n"
                 f"{path.name}  ·  文件内 0.25–{(START+N)/FS:g} s  ·  纵轴独立", fontsize=15)
    time = (START + np.arange(N // BIN)*BIN + (BIN-1)/2)/FS
    for i, (ax, ch) in enumerate(zip(axes.flat, channels), 1):
        assert np.isclose(ch.properties["wf_increment"] * FS, 1)
        assert ch.properties["unit_string"].lower() == "volts"
        assert ch.properties["NI_ChannelName"].endswith(f"Mod{(i-1)//4+1}/ai{(i-1)%4}")
        v = np.asarray(ch[START:START+N], dtype=np.float64) * 1000
        b = v.reshape(-1, BIN)
        assert np.isfinite(v).all()
        color = "#b05925" if i in suspect else "#146a80"
        ax.fill_between(time, b.min(axis=1), b.max(axis=1), color=color, alpha=.28)
        ax.plot(time, b.mean(axis=1), color=color, linewidth=.75)
        ax.set_title(f"CH{i:02d}   |   峰峰值 {np.ptp(v):.3f} mV", loc="left", fontsize=10, color=color)
        ax.set_ylabel("mV")
        ax.ticklabel_format(axis="y", style="plain", useOffset=False)
        ax.yaxis.set_major_locator(MaxNLocator(4))
        ax.grid(alpha=.19)
    axes[0,0].set(xlim=(START/FS, (START+N)/FS), xticks=np.linspace(START/FS, (START+N)/FS, 5))
    fig.supxlabel(f"文件内时间 (s)  |  阴影：每 {BIN/FS*1000:g} ms 的原始最小至最大值；实线：均值；橙色：先前质检可疑")
    output = OUT / f"{stem}{'_0p3s' if SHORT else ''}.png"
    fig.savefig(output, dpi=145)
    plt.close(fig)
    td.close()
    print(output)
