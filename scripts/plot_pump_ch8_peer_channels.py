"""Compare simultaneous channels for the three September 21 CH8 repeats."""
import numpy as np
from matplotlib import ticker

from plot_pump_ch8_early_example import (
    CASES, OUTPUT, levels, load_channels, phase_legend, plot_column, plot_style, plt,
)

ALL_GROUPS = ((8, 1, 2, 3, 4, 5), (6, 7, 9, 10, 11, 12))
FOCUS = ((8, 4, 3, 2, 1),)


def plot_grid(traces, groups, band_limits, wide_limits, name):
    n = len(groups[0])
    rows = 3 * len(groups)
    fig, axes = plt.subplots(rows, n, figsize=(3.05*n, 2.0*rows + (1.8 if rows == 3 else 1.5)),
                             layout="constrained", squeeze=False)
    fig.get_layout_engine().set(rect=(0, 0, 1, .913))
    for g, channels in enumerate(groups):
        for i, ch in enumerate(channels):
            column = axes[3*g:3*g+3, i]
            d = traces[ch]
            plot_column(column, d, detailed=False, mark_times=False)
            q = d["meta"]["quality"][ch-1]
            flag = "（质检标记）" if q["automatic_bad"] or q["automatic_suspect"] else ""
            color = "#984128" if flag else "#175f7d" if ch == 8 else "#243848"
            column[0].set_title(f"CH{ch}{flag}", loc="left", fontsize=12, color=color, pad=6,
                                fontweight="bold" if ch == 8 else "normal")
            column[0].yaxis.set_major_locator(ticker.MaxNLocator(nbins=3))
            column[0].yaxis.set_major_formatter(ticker.FuncFormatter(lambda value, _: f"{value:.4g}"))
            column[0].tick_params(labelbottom=False)
            column[1].set(yscale="log", ylim=wide_limits)
            column[1].tick_params(labelbottom=False, labelleft=i == 0)
            column[2].set(ylim=band_limits, xlabel="采集时间（s）" if 3*g+3 == rows else "")
            column[2].yaxis.set_major_locator(ticker.LogLocator(base=10, numticks=7))
            column[2].tick_params(labelleft=i == 0)
            for ax in column:
                ax.tick_params(axis="both", labelsize=8)
                ax.set_xticks([0, 30, 60, 90, 120])
            if i == 0:
                for ax, label in zip(column, ("电压（V）", "宽带 RMS（mV）", "4 kHz RMS（µV）")):
                    ax.set_ylabel(label, fontsize=9.5)
    case = traces[8]["case"]
    fig.suptitle(f"9 月 21 日水泵启停 · 第 {case[-1]} 次 · 同次采集的通道对照",
                 y=.987, fontsize=17, fontweight="bold")
    phase_legend(fig)
    fig.supxlabel("30 s 启动，60 s 调频，90 s 停泵（手工记录）。电压纵轴各通道自适应；"
                  "两种 RMS 跨通道共用对数轴（0.1 s 宽带 / 1 s、3.95–4.05 kHz）。斜纹为记录结束。",
                  fontsize=9, color=".34")
    fig.savefig(OUTPUT / f"pump_20260921_{case}_{name}.png", dpi=155)
    plt.close(fig)


def main():
    plot_style()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    records = [load_channels(case, tuple(range(1, 13))) for case in CASES]

    def shared_limits(key):
        x = [d[key] for traces in records for d in traces.values()]
        return (10 ** np.floor(np.log10(min(np.min(a) for a in x))),
                10 ** np.ceil(np.log10(max(np.max(a) for a in x))))

    band_limits, wide_limits = shared_limits("narrow"), shared_limits("broad")
    for traces in records:
        print(traces[8]["case"], flush=True)
        for ch, data in traces.items():
            _, broad, narrow = levels(data)
            print(f"  CH{ch:02d}  wide mV {np.round(broad, 3)}  4k uV {np.round(narrow, 2)}")
        plot_grid(traces, ALL_GROUPS, band_limits, wide_limits, "all_channels")
    plot_grid(records[0], FOCUS, band_limits, wide_limits, "focus_channels")


if __name__ == "__main__":
    main()
