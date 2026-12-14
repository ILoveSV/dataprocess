"""Reproduce the two CH5 figures from the same pump run."""
import argparse
from pathlib import Path

import numpy as np
from fit_intrinsic_pulse_formula import FS, channels, segment, template
from pump_comb_audit import OUT, plot_waveform_example
from shape_plots import plt


def plot_cycle(path):
    with channels(path) as ch:
        cycle, freq, _ = template(ch[4], 7)
        raw = segment(ch[4], 7, 7.1)
    period = 1e6 / freq
    y = np.roll(cycle, 8)
    t = np.arange(len(y)) * period / len(y)
    print(freq, period, y.max(), y.min(), t[y.argmin()] - t[y.argmax()])
    fig, axes = plt.subplots(2, 1, figsize=(8, 5.1), layout="constrained")
    v = (raw - raw.mean()) * 1000
    x = np.arange(len(raw)) * 1e6 / FS
    # Mark one repeat between successive negative peaks in the raw trace.
    start = np.argmin(v[x < period])
    axes[0].plot(x[:250], v[:250], color="#204b67", lw=1.3)
    axes[0].axvspan(x[start], x[start]+period, color="#72b9ad", alpha=.24)
    axes[0].set(xlim=(0, 600), xlabel="相对时间 (μs)")
    axes[1].plot(t, y, ".-", color="#204b67", lw=1.4, ms=4)
    for label, idx, pos in [("衰减振铃", 21, (34, 11)),
                            ("反向尖峰", y.argmin(), (85, -15))]:
        axes[1].annotate(label, (t[idx], y[idx]), pos,
                         arrowprops=dict(arrowstyle="->", color="#8a4322"))
    axes[1].set(xlim=(0, period), xlabel="周期内时间 (μs)")
    for ax in axes:
        ax.set(ylabel="去均值电压 (mV)", ylim=(-25, 18))
        ax.spines[["top","right"]].set_visible(False)
    fig.savefig(OUT / "ch5_period.pdf")
    fig.savefig(OUT / "ch5_period.png", dpi=150)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("record", type=Path)
    path = parser.parse_args().record
    if path.name != "20261112221636.655241-1.tdms":
        parser.error("Expected the 11/12 TC2 4 m pump record")
    plot_cycle(path)
    plot_waveform_example(path, OUT / "ch5_pump.pdf")
