"""Compare averaging windows on the same pump record."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

root = Path(__file__).resolve().parents[1]
with np.load(root / "experiments/20261112_pump/cache/3m1/features.npz") as z:
    data = z["slow_mean"][:1200, [0, 7]].astype(float) * 1000

plt.rcParams.update({"font.family": "Microsoft YaHei", "axes.unicode_minus": False})
fig, axes = plt.subplots(2, 5, figsize=(17, 5.5), sharex=True, sharey="row", layout="constrained")
for i, ch in enumerate((1, 8)):
    x = data[:, i] - np.median(data[50:150, i])
    for ax, n in zip(axes[i], (1, 5, 10, 20, 50)):
        y = x.reshape(-1, n).mean(1)
        ax.stairs(y, np.arange(len(y)+1)*n/10, baseline=None, color="#147883", lw=.9)
        for mark in (25, 50, 90):
            ax.axvline(mark, color="#ad6941", lw=.7, ls="--")
        ax.set_title(f"{n/10:g} s 窗 · {len(y)} 点", fontsize=10)
        ax.set_xlim(0, 120)
        ax.set_xticks([0, 30, 60, 90, 120])
        ax.grid(alpha=.17)
        print(ch,n/10,np.ptp(y))
    axes[i,0].set_ylabel(f"CH{ch} 均值偏移 (mV)")
fig.suptitle("11/12 TC2 水泵 3 m | 同一条记录，比较五种均值窗长")
fig.supxlabel("文件内时间 (s)  |  各行共用纵轴  |  相对同通道 5–15 s 参考电平  |  虚线：名义操作时刻")
fig.savefig(root / "analysis/shape_gallery/pump_mean_window_comparison.png", dpi=150)
