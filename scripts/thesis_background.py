"""Chapter 5: measured channel spectra and cross-day background structure."""
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.signal import welch
from inspect_raw_excursions import channels, segment, FS
from shape_plots import plt

OUT = Path(__file__).resolve().parents[1] / "analysis/background_period_inventory"
COLORS = ["#1e557b", "#a04b22", "#137762"]


def save(fig, name):
    for ax in fig.axes:
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="x", visible=False)
    fig.savefig(OUT / (name + ".pdf"))
    plt.close(fig)


def compare(record):
    with channels(record) as ch:
        raw = {k: segment(ch[k-1], 7, 8.2) for k in (4, 5, 6, 8)}
    fig, axes = plt.subplots(2, 2, figsize=(9, 4.6), layout="constrained")
    for j, k in enumerate([5, 8]):
        v = raw[k]
        mv = 1000*(v-v.mean())
        axes[0,j].plot(np.arange(800)*1e3/FS, mv[:800], lw=.8, color=COLORS[j])
        axes[0,j].set(title=f"TC2 CH{k}  ({v.mean():.3f} V)", xlabel="时间 (ms)",
                      ylim=(-25, 20), xlim=(0, 2))
        f, p = welch(mv, FS, nperseg=80000, noverlap=0)
        axes[1,j].plot(f[:41], 10*np.log10(p[:41]), color=COLORS[j])
        axes[1,j].set(xlim=(0, 200), xlabel="频率 (Hz)", ylim=(-95, 12))
        print(k, v.mean(), f[1:41][np.argmax(p[1:41])])
    axes[0,0].set_ylabel("去均值电压 (mV)")
    axes[1,0].set_ylabel("功率谱密度 [dB re 1 mV²/Hz]")
    save(fig, "ch5_compare")
    fig, axes = plt.subplots(3, 1, figsize=(8.6, 5.2), sharex=True, layout="constrained")
    for ax, k, color in zip(axes, (4,5,6), COLORS):
        f, p = welch(raw[k]*1000, FS, nperseg=80000, noverlap=0)
        ax.plot(f[:10001]/1000, 10*np.log10(p[:10001]), lw=.65, color=color)
        ax.set(xlim=(0,50), ylim=(-94, 12), ylabel=f"CH{k}  (dB)")
    axes[-1].set_xlabel("频率 (kHz)")
    save(fig, "ch5_combs")


def drift():
    d = pd.read_csv(OUT/"per_record_fundamentals.csv")
    scales = pd.read_csv(OUT/"common_drift_fingerprint.csv")
    fig, axes = plt.subplots(2, 2, figsize=(9.4, 5.8), layout="constrained")
    for j, tc in enumerate(["TC1", "TC2"]):
        v = d[(d.detector == tc) & d.verified & (d.day > "2026-05-12")]
        ref = v[v.day == ["2026-06-17","2026-08-06"][j]].groupby("ch").frequency_hz.median()
        for i, (day, q) in enumerate(v.groupby("day")):
            row = q.groupby("ch").frequency_hz.median()
            axes[0,j].plot(row.index, row/1000, ".-", lw=.9, alpha=.85)
        axes[0,j].set(title=tc, xticks=range(1,13), xlabel="通道编号")
        u = scales[(scales.detector == tc) & (scales.day > "2026-05-12")]
        a = u.groupby("day").common_scale.median()
        for k in ref.index:
            if k == 8 and j == 1:
                continue
            b = v[v.ch==k].groupby("day").frequency_hz.median().reindex(a.index)
            axes[1,j].plot(range(len(a)), 100*(b/ref[k]-1), ".-", lw=.8, alpha=.8)
        axes[1,j].plot(range(len(a)), 100*(a-1), "k--", lw=1.2)
        axes[1,j].set_xticks(range(len(a)), [s[5:].replace("-", "/") for s in a.index],
                             rotation=40)
        axes[1,j].set_xlabel("采集日期（月/日）")
    axes[0,0].set_ylabel("基频中位数 (kHz)")
    axes[1,0].set_ylabel("相对参考日变化 (%)")
    save(fig, "ch5_drift")


if __name__ == "__main__":
    path = Path(sys.argv[1])
    if path.name != "20261112221636.655241-1.tdms":
        raise ValueError(path)
    compare(path)
    drift()
