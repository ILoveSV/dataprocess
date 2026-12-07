"""Plot per-channel carrier-band RMS from the 2026-08-06 Welch archive."""

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, NullLocator, ScalarFormatter


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "experiments/20260806"
OUT = ROOT / "analysis/vfd_carrier_narrowband_rms_20261127"
DETECTORS = ("TC1", "TC2")
BANDS = (4000, 8000, 12000)
HALF_WIDTH_HZ = 30
CHANNELS = np.arange(1, 13)
SPEEDS = (30, 50)
STATES = (
    (0, "通电停机", "#667085", "o"),
    (4, "4 kHz 载波", "#027E83", "s"),
    (8, "8 kHz 载波", "#CF5329", "D"),
    (12, "12 kHz 载波", "#6148A6", "^"),
)


def load_rms() -> pd.DataFrame:
    health = pd.read_csv(SOURCE / "channel_health.csv").set_index(["case_id", "channel_index"])
    rows = []
    for detector in DETECTORS:
        cases = [(0, 0, "vfd_stop")] + [
            (speed, setting, f"{setting}k_{speed}hz")
            for speed in SPEEDS
            for setting, *_ in STATES[1:]
        ]
        for speed, setting, suffix in cases:
            case = f"vfd_{detector.lower()}_{suffix}"
            path = SOURCE / "exact_archive" / case
            if not (path / "COMPLETE").is_file():
                raise ValueError(f"Incomplete archive: {case}")
            with np.load(path / "welch.npz") as archive:
                frequency = archive["frequency_hz"]
                psd = archive["psd_mean"]
            df = frequency[1] - frequency[0]
            if psd.shape != (len(CHANNELS), len(frequency)) or not np.isclose(frequency[-1], 200000):
                raise ValueError(f"Unexpected PSD dimensions or sample rate: {case}")
            for center in BANDS:
                keep = abs(frequency - center) <= HALF_WIDTH_HZ
                rms = 1e6 * np.sqrt(psd[:, keep].sum(axis=1) * df)
                if not np.all(np.isfinite(rms) & (rms > 0)):
                    raise ValueError(f"Invalid RMS values: {case}, {center}")
                for channel, value in zip(CHANNELS, rms):
                    rows.append(dict(detector=detector, case_id=case, output_hz=speed,
                                     carrier_khz=setting, channel=channel, band_center_hz=center,
                                     band_half_width_hz=HALF_WIDTH_HZ, rms_uv=value,
                                     flagged=health.at[(case, channel), "automatic_bad"]))
    return pd.DataFrame(rows)


def plot(data: pd.DataFrame, detector: str, limits: dict[int, tuple[float, float]]) -> None:
    plt.rcParams.update({"font.sans-serif": ["Microsoft YaHei", "SimHei", "Arial"],
                         "axes.unicode_minus": False, "axes.spines.top": False,
                         "axes.spines.right": False, "text.color": "#152B39"})
    current = data[data.detector.eq(detector)]
    fig, axes = plt.subplots(2, 3, figsize=(15.6, 7.6), sharex=True, sharey="col")
    fig.subplots_adjust(left=.079, right=.981, bottom=.15, top=.785, wspace=.145, hspace=.285)
    fig.text(.079, .947, f"{detector}  |  VFD 载波扫描：逐通道窄带 RMS", fontsize=20, weight="bold")
    fig.text(.079, .892, "2026-08-06   ·   上排运行 30 Hz，下排运行 50 Hz   ·   同一通道的点并列显示各载波设置",
             fontsize=11, color="#4D5C67")
    handles = [Line2D([], [], color=color, marker=marker, linestyle="none", markersize=6, label=label)
               for _, label, color, marker in STATES]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(.073, .878), ncol=4,
               frameon=False, handletextpad=.25, columnspacing=1.45, fontsize=10)
    fig.supylabel("窄带 RMS (µV，对数刻度)", x=.023, fontsize=11)
    fig.supxlabel("采集通道", y=.091, fontsize=11)
    fig.text(.079, .039, "灰底：本批质检标记异常，数值仍显示。   停机参考在两排复用；同一频带在 TC1 和 TC2 使用相同纵轴。",
             fontsize=9.5, color="#4D5C67")
    offsets = (-.29, -.10, .10, .29)
    for row, speed in enumerate(SPEEDS):
        for col, center in enumerate(BANDS):
            ax = axes[row, col]
            section = current[current.band_center_hz.eq(center) & current.output_hz.isin([0, speed])]
            for channel in sorted(section.loc[section.flagged, "channel"].unique()):
                ax.axvspan(channel - .49, channel + .49, color="#EAEDF0", lw=0, zorder=0)
            for (setting, _, color, marker), offset in zip(STATES, offsets):
                points = section[section.carrier_khz.eq(setting)].sort_values("channel")
                assert np.array_equal(points.channel.to_numpy(), CHANNELS)
                ax.scatter(CHANNELS + offset, points.rms_uv, c=color, marker=marker, s=23,
                           linewidths=.35, edgecolors="white", zorder=3)
            ax.set_title(f"运行 {speed} Hz  |  {center / 1000:g} kHz ± {HALF_WIDTH_HZ} Hz",
                         fontsize=12, loc="left", pad=8)
            ax.set_yscale("log")
            low, high = limits[center]
            ax.set(ylim=(low, high), xlim=(.47, 12.53), xticks=CHANNELS)
            tick_values = [v for v in (2, 3, 5, 10, 20, 30, 50, 100, 200, 500, 1000, 2000, 5000)
                           if low <= v <= high and (high <= 100 or v not in (3, 30))]
            ax.yaxis.set_major_locator(FixedLocator(tick_values))
            ax.yaxis.set_major_formatter(ScalarFormatter())
            ax.yaxis.set_minor_locator(NullLocator())
            ax.tick_params(axis="x", labelbottom=True, labelsize=9, length=0, pad=5)
            ax.tick_params(axis="y", labelsize=9, length=0)
            ax.grid(True, axis="y", color="#DCE3E7", lw=.65)
            ax.set_axisbelow(True)
            for spine in ("left", "bottom"):
                ax.spines[spine].set_color("#A8B4BE")
    fig.savefig(OUT / f"{detector.lower()}_carrier_narrowband_rms.png", dpi=185, facecolor="white")
    plt.close(fig)


def main() -> None:
    data = load_rms()
    limits = {int(center): (min(3., rows.rms_uv.min() * .85), max(50., rows.rms_uv.max() * 1.15))
              for center, rows in data.groupby("band_center_hz")}
    limits[12000] = (limits[12000][0], max(1000., limits[12000][1]))
    OUT.mkdir(parents=True, exist_ok=True)
    data.to_csv(OUT / "carrier_narrowband_rms.csv", index=False, encoding="utf-8-sig", float_format="%.6f")
    for detector in DETECTORS:
        plot(data, detector, limits)
    print(f"{len(data)} channel-band values; band limits in uV: {limits}")
    print(OUT)


if __name__ == "__main__":
    main()
