"""Plot comparable CH8 switching traces from the September 21 feature archive."""
import json
from pathlib import Path

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from shape_plots import plt

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "experiments/20260921_switching/cache"
OUTPUT = ROOT / "analysis/pump_onoff_evidence_20261126"
CASES = ("g111_r3", "g111_r4", "g111_r5")
CHANNEL = "cDAQ9188-1B5105DMod2/ai3"
COMMANDS = [(30, "30 s  启动至 50 Hz"), (60, "60 s  调至 30 Hz"), (90, "90 s  停泵")]
STABLE = [(5, 25), (42, 57), (72, 87), (97, 117)]
VOLT, WIDE, NARROW = "#2b7a72", "#175f7d", "#6b438a"
RUN50, RUN30, FADE, CMD = "#d89049", "#6a9e58", "#9daab7", "#ae432b"
Y_LABELS = ("CH8 电压（V）", "宽带 RMS（mV）", "4 kHz 窄带 RMS（µV）")


def load_channels(case, channels):
    columns = np.asarray(channels) - 1
    with np.load(ARCHIVE / f"{case}.npz", allow_pickle=False) as z:
        meta = json.loads(str(z["meta"]))
        if meta["fs"] != 400_000 or meta["channel_properties"][7]["NI_ChannelName"] != CHANNEL:
            raise ValueError(f"Unexpected extraction metadata: {case}")
        mean = z["slow_mean"][:, columns]
        low = z["low1k"][:, columns].reshape(len(mean), 100, len(columns))
        broad = z["broadband_rms"][:, columns] * 1000
        index = list(meta["bands"]).index("carrier4k")
        if meta["bands"]["carrier4k"] != [3950, 4050]:
            raise ValueError("Unexpected 4 kHz band")
        narrow = np.sqrt(z["bandpower"][:, columns, index]) * 1e6
    if not (np.isfinite(low).all() and np.isfinite(broad).all() and np.isfinite(narrow).all()
            and (narrow > 0).all() and np.allclose(mean, low.mean(axis=1))):
        raise ValueError(f"Unexpected archived data: {case}")
    lower, upper = low.min(axis=1), low.max(axis=1)
    return {ch: dict(case=case, meta=meta, mean=mean[:, i], lower=lower[:, i], upper=upper[:, i],
                     broad=broad[:, i], narrow=narrow[:, i]) for i, ch in enumerate(channels)}


def load(case):
    return load_channels(case, (8,))[8]


def levels(data):
    t = (np.arange(len(data["mean"])) + .5) / 10
    broad = [np.median(data["broad"][(t >= a) & (t < b)]) for a, b in STABLE]
    narrow = [np.median(data["narrow"][a:b]) for a, b in STABLE]
    return t, broad, narrow


def plot_column(axes, data, *, detailed, mark_times=True):
    voltage, rms, band = axes
    t, broad, narrow = levels(data)
    for ax in axes:
        ax.axvspan(40, 60, color=RUN50, alpha=.14, lw=0)
        ax.axvspan(72, 90, color=RUN30, alpha=.15, lw=0)
        for a, b in [(30, 40), (60, 72), (90, 95)]:
            ax.axvspan(a, b, color=FADE, alpha=.15, lw=0)
        for s, label in COMMANDS:
            ax.axvline(s, color=CMD, ls="--", lw=.9)
            if ax is voltage and mark_times:
                ax.text(s+1, .97, label if detailed else f"{s} s", transform=ax.get_xaxis_transform(),
                        va="top", fontsize=9, color=CMD)
        duration = data["meta"]["duration_s"]
        ax.set(xlim=(0, duration if detailed else 124), xticks=np.arange(0, 121, 10 if detailed else 20))
        if not detailed and duration < 124:
            ax.axvspan(duration, 124, facecolor=".96", edgecolor=".86", hatch="///", lw=0)
        ax.grid(axis="y", color=".88")
        ax.set_axisbelow(True)
    voltage.fill_between(t, data["lower"], data["upper"], color=VOLT, lw=0, alpha=.22)
    voltage.plot(t, data["mean"], color=VOLT, lw=1.0)
    rms.plot(t, data["broad"], color=WIDE, lw=1.05)
    band.stairs(data["narrow"], np.arange(len(data["narrow"]) + 1), color=NARROW, lw=1.05, baseline=None)
    band.set(yscale="log", xlabel="采集开始后的时间（s）")

    if detailed:
        voltage.set_title("时域电压：0.1 s 均值与窗内 1 ms 均值的最小–最大范围", loc="left", fontsize=11)
        rms.set_title("时域波动：0.1 s 去均值 RMS（未选频带）", loc="left", fontsize=11)
        band.set_title("窄带波动：3.95–4.05 kHz RMS，1 s 一窗（纵轴对数）", loc="left", fontsize=11)
        rms.set_ylim(0, 1.15 * data["broad"].max())
        for ax, values, color, fmt in ((rms, broad, WIDE, ".0f"), (band, narrow, NARROW, ",.0f")):
            for (a, b), value in zip(STABLE, values):
                ax.hlines(value, a, b, color=color, lw=.8, linestyles=":")
                ax.annotate(f"{value:{fmt}}", ((a+b)/2, value), xytext=(0, 12), textcoords="offset points",
                            ha="center", fontsize=9, color=color,
                            bbox={"fc": "white", "ec": "none", "alpha": .88})


def plot_style():
    plt.rcParams.update({"font.family": "Microsoft YaHei", "axes.unicode_minus": False,
                         "axes.spines.top": False, "axes.spines.right": False})


def phase_legend(fig):
    legend = [Line2D([], [], color=VOLT, label="0.1 s 电压均值"),
              Patch(facecolor=VOLT, alpha=.22, label="1 ms 均值范围"),
              Line2D([], [], ls="--", color=CMD, label="手工指令"),
              Patch(facecolor=FADE, alpha=.3, label="估计过渡"),
              Patch(facecolor=RUN50, alpha=.3, label="50 Hz 运行"),
              Patch(facecolor=RUN30, alpha=.3, label="30 Hz 运行"),
              Patch(facecolor="white", edgecolor=".7", label="通电停泵")]
    fig.legend(handles=legend, loc="upper center", bbox_to_anchor=(.5, .947),
               ncol=7, frameon=False, borderaxespad=0, fontsize=8.5)


def render(records):
    detailed = len(records) == 1
    fig, axes = plt.subplots(3, len(records), figsize=(13.1 if detailed else 15.4, 8.6),
                             squeeze=False, sharex="col", sharey="row", layout="constrained")
    fig.get_layout_engine().set(rect=(0, 0, 1, .918))
    for i, data in enumerate(records):
        plot_column(axes[:, i], data, detailed=detailed)
        if not detailed:
            axes[0, i].set_title(f"第 {data['case'][-1]} 次  |  {data['meta']['duration_s']:.1f} s",
                                 loc="left", fontsize=12, pad=7)
    for ax, label in zip(axes[:, 0], Y_LABELS):
        ax.set_ylabel(label)
    axes[2, 0].set_ylim(10, max(r["narrow"].max() for r in records) * 2.4)
    if not detailed:
        axes[1, 0].set_ylim(0, max(r["broad"].max() for r in records) * 1.12)
        axes[2, 0].set_ylabel("4 kHz 窄带 RMS（µV，对数）")

    title = (f"9 月 21 日水泵启停：CH8 第 {records[0]['case'][-1]} 次记录"
             if detailed else "9 月 21 日水泵启停：CH8 三次重复对照")
    fig.suptitle(title, fontsize=17, fontweight="bold", y=.987)
    phase_legend(fig)
    notes = (f"{records[0]['case']}  |  {Path(records[0]['meta']['source']).name}  |  数字为各稳定段中位数。"
             if detailed else "三列纵轴相同。上：时域电压；中：0.1 s 去均值 RMS；下：3.95–4.05 kHz RMS。")
    fig.supxlabel(notes + " 指令与采集无硬件同步标记。", fontsize=9, color=".35")
    name = records[0]["case"] if detailed else "3_repeats"
    fig.savefig(OUTPUT / f"ch8_pump_20260921_{name}.png", dpi=160)
    plt.close(fig)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    plot_style()
    records = [load(case) for case in CASES]
    for data in records:
        _, broad, narrow = levels(data)
        print(data["case"], "voltage means [V]", np.round([data["mean"].min(), data["mean"].max()], 3),
              "broadband medians [mV]", np.round(broad, 2),
              "narrow medians [uV]", np.round(narrow, 2), "narrow min/max", data["narrow"].min(),
              data["narrow"].max())
        render([data])
    render(records)


if __name__ == "__main__":
    main()
