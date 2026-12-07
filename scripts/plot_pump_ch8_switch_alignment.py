"""Align TC2 CH8 raw voltage and frozen RUN scores to the Nov 12 pump commands."""
import csv
import json
from pathlib import Path

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from nptdms import TdmsFile
from scipy.fft import rfft

from analyze_20261112_pump import CASES as OPERATOR_LOG
from shape_preprocess import FS, WINDOW
from shape_plots import plt

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "experiments/20261112_pump"
MODEL = ROOT / "analysis/narrowband_transfer_20261124/pump"
OUT = ROOT / "analysis/pump_onoff_evidence_20261126"
CASES = ("2m1", "3m1", "4m1")
CHANNEL = "cDAQ9188-1B5105DMod2/ai3"
COLORS = {"RUN50": "#d68e44", "RUN30": "#64a236", "TRANSITION": "#abb8c2"}
VOLTAGE, BAND, SCORE, COMMAND = "#15708b", "#6b438a", "#175b83", "#af4630"


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def voltage_windows(path, duration):
    hann = np.hanning(WINDOW + 1)[:-1]
    df = FS / WINDOW
    a, b = (round(f / df) for f in (3960, 4020))
    scale = 2 * df / (FS * np.dot(hann, hann))
    rows = []
    with TdmsFile.open(path) as td:
        group, = td.groups()
        ch = group.channels()[7]
        prop = ch.properties
        if (td.file_status.incomplete_final_segment or prop["NI_ChannelName"] != CHANNEL
                or not np.isclose(prop["wf_increment"] * FS, 1, atol=0, rtol=1e-9)
                or prop["wf_start_offset"] != 0 or len(ch) != round(duration * FS)):
            raise ValueError(f"Unexpected CH8 metadata or length in {path}")
        for lo in range(0, len(ch), 100 * WINDOW):
            hi = min(lo + 100 * WINDOW, len(ch))
            x = ch[lo:hi]
            if len(x) != hi - lo or not np.isfinite(x).all():
                raise ValueError(f"Incomplete/nonfinite CH8 voltage in {path} at {lo}")
            # Plot the last partial window too; no RMS is assigned to it.
            k, rem = divmod(len(x), WINDOW)
            if k:
                y = x[:k * WINDOW].reshape(k, WINDOW)
                mean = y.mean(axis=1)
                power = np.sum(abs(rfft((y - mean[:, None]) * hann, axis=1)[:, a:b+1])**2, axis=1)
                rows.append(np.column_stack(((lo + (np.arange(k) + .5) * WINDOW) / FS,
                                             mean * 1e3, y.min(1) * 1e3, y.max(1) * 1e3,
                                             np.sqrt(power * scale) * 1e6)))
            if rem:
                tail = x[-rem:]
                rows.append(np.array([[(hi - rem / 2) / FS, tail.mean() * 1e3,
                                       tail.min() * 1e3, tail.max() * 1e3, np.nan]]))
    return np.concatenate(rows).T


def draw_column(axes, data, phases, commands, duration, scores, threshold, *, xlim, zoom=False):
    t, mean, low, high, rms = data
    ax = axes[0]
    ax.fill_between(t, low, high, color=VOLTAGE, alpha=.23, lw=0)
    ax.plot(t, mean, color=VOLTAGE, lw=.85)
    axes[1].plot(t, rms, color=BAND, lw=.85)
    axes[1].set_yscale("log")
    axes[2].axhline(threshold, color=".4", ls=":", lw=.9)
    axes[2].plot([float(r["end_s"]) for r in scores], [float(r["score"]) for r in scores],
                 "o-", ms=3.1, lw=1.1, color=SCORE)
    axes[2].set(ylim=(-.055, 1.055), yticks=[0, .5, 1], xlabel="采集开始后的时间 (s)", xlim=xlim)
    for a in axes:
        a.grid(axis="y", alpha=.20)
        a.set_axisbelow(True)
        a.axvspan(5, 15, facecolor="#e9bd68", alpha=.16, lw=0, zorder=-2)
        if duration < xlim[1]:
            a.axvspan(duration, xlim[1], facecolor=".95", edgecolor=".86", hatch="///", lw=0)
    for phase in phases:
        lo, hi, state = float(phase["start_s"]), float(phase["end_s"]), phase["state"]
        if state in COLORS:
            for a in axes:
                a.axvspan(lo, hi, color=COLORS[state], alpha=.14, lw=0, zorder=-3)
    running = False
    for lo, state in commands:
        binary = (state != "STOP") != running
        running = state != "STOP"
        if not xlim[0] < lo < xlim[1]:
            continue
        for a in axes:
            a.axvline(lo, ls="--", color=COMMAND if binary else "#69737c",
                      lw=1.05 if binary else .65, alpha=.85)
        if binary:
            label = f"{'RUN' if running else 'STOP'} {lo:g}s"
            offset = -3 if lo > xlim[1] - (7 if zoom else 19) else 3
            ax.annotate(label, (lo, .97), xycoords=ax.get_xaxis_transform(),
                        xytext=(offset, 0), textcoords="offset points",
                        ha="right" if offset < 0 else "left", va="top",
                        fontsize=8, color=COMMAND)
    if zoom:
        for at in (60, 65, 125):
            if xlim[0] < at < xlim[1]:
                r = next(r for r in scores if float(r["end_s"]) == at)
                axes[2].annotate(f"{at} s", (at, float(r["score"])), xytext=(0, 7),
                                 textcoords="offset points", ha="center", fontsize=8, color=SCORE)


def render(name, columns, threshold):
    zoom = len(columns) == 2
    fig, axes = plt.subplots(3, len(columns), figsize=(15.8 if not zoom else 12.8, 8.1),
                             sharex="col", sharey="row", layout="constrained")
    fig.get_layout_engine().set(rect=(0, 0, 1, .925))
    for i, (data, phases, commands, duration, scores, xlim, title) in enumerate(columns):
        draw_column(axes[:, i], data, phases, commands, duration, scores, threshold,
                    xlim=xlim, zoom=zoom)
        axes[0, i].set_title(title, fontsize=12, loc="left", pad=8)
        if not zoom:
            axes[1, i].set_ylim(5, 850)
    for a, title in zip(axes[:, 0], ("CH8 绝对电压 (mV)", "3.99 kHz 附近 RMS (µV)", "CH8 运行得分")):
        a.set_ylabel(title)
    fig.suptitle("4 m 两次停泵：对齐手工 STOP 时间" if zoom else "11 月 12 日水泵启停：TC2 CH8 对齐手工指令",
                 fontsize=17, fontweight="bold", y=.987)
    handles = [Patch(facecolor=VOLTAGE, alpha=.23, label="0.1 s 原始最小–最大值"),
               Line2D([], [], color=VOLTAGE, label="0.1 s 电压均值"),
               Patch(facecolor=COLORS["TRANSITION"], alpha=.3, label="名义过渡（约 10 s）"),
               Patch(facecolor=COLORS["RUN50"], alpha=.3, label="50 Hz 稳态"),
               Patch(facecolor=COLORS["RUN30"], alpha=.3, label="30 Hz 稳态"),
               Line2D([], [], color=COMMAND, ls="--", label="RUN/STOP 指令"),
               Line2D([], [], color="#69737c", ls="--", label="调频指令")]
    fig.legend(handles=handles, ncol=7, fontsize=8, frameon=False, loc="upper center",
               bbox_to_anchor=(.5, .956), borderaxespad=0)
    fig.supxlabel("白底：通电停机（无标签的文件尾部也不着色）；黄底：5–15 s 停机参考；斜纹：记录结束。"
                  " 运行得分的圆点位于 5 s 窗结束时刻，阈值 0.5。", fontsize=9)
    fig.savefig(OUT / name, dpi=160)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "Microsoft YaHei", "axes.unicode_minus": False,
                         "axes.spines.top": False, "axes.spines.right": False})
    inventory = {r["case"]: r for r in table(EXPERIMENT / "inventory.csv")}
    schedule = table(EXPERIMENT / "state_intervals.csv")
    timeline = table(MODEL / "model_timeline.csv")
    threshold = json.loads((MODEL / "model_CH8_diagnostic.json").read_text())["threshold"]
    columns = []
    for case in CASES:
        r = inventory[case]
        duration = float(r["duration_s"])
        data = voltage_windows(Path(r["source"]), duration)
        phases = [r for r in schedule if r["case"] == case]
        scores = [r for r in timeline if r["model"] == "CH8_diagnostic"
                  and r["key"] == f"20261112_{case}" and float(r["start_s"]) >= 15]
        columns.append((data, phases, OPERATOR_LOG[case][1], duration, scores, (0, 131),
                        f"{case[0]} m  |  记录 {duration:.1f} s"))
        print(case, data.shape, "mean mV range", data[1].min(), data[1].max(),
              "band max uV", np.nanmax(data[4]), flush=True)
    render("tc2_ch8_pump_switch_alignment.png", columns, threshold)
    detail = columns[-1][:-2]
    render("tc2_ch8_pump_stop_zoom_4m.png", [
        (*detail, (35, 71), "第一次停泵｜45 s 按 STOP"),
        (*detail, (106, 127), "第二次停泵｜115 s 按 STOP"),
    ], threshold)


if __name__ == "__main__":
    main()
