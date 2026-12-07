"""Read raw TDMS examples without filtering, resampling, or phase fitting."""
from pathlib import Path
from contextlib import contextmanager

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from nptdms import TdmsFile


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis/raw_excursions_20261201"
FS = 400_000


@contextmanager
def channels(path):
    with TdmsFile.open(path) as td:
        group, = td.groups()
        ch = group.channels()
        assert all(np.isclose(c.properties["wf_increment"] * FS, 1) for c in ch)
        yield ch


def segment(ch, start, stop):
    return ch[round(start * FS):round(stop * FS)]


def pick(ch, start, stop, baseline, crossing, longest=False):
    x = segment(ch, start, stop)
    mask = x < baseline - .5
    candidates = (np.flatnonzero(mask[1:] & ~mask[:-1]) + 1 if crossing
                  else np.array([np.argmax(np.abs(np.diff(x))) + 1]))
    if not len(candidates):
        raise ValueError("No downward crossing")
    if longest:
        ends = np.flatnonzero(mask[:-1] & ~mask[1:]) + 1
        ends = np.r_[ends, len(x)]
        i = max(candidates, key=lambda j: ends[np.searchsorted(ends, j)] - j)
    else:
        i = candidates[np.argmin(abs(candidates - len(x) / 2))]
    return round(start * FS) + i


def draw(ax, ch, i, left_ms, right_ms, baseline=0, scale=1, **kwargs):
    offsets = np.arange(round(left_ms * FS / 1000), round(right_ms * FS / 1000) + 1)
    raw = ch[i+offsets[0]:i+offsets[-1]+1]
    ax.plot(offsets * 1000 / FS, scale * (raw - baseline), lw=.75, **kwargs)
    return raw


def inspect(fig, details, row, title, ch, pre, center, others=()):
    ref = segment(ch, pre, pre + .1)
    baseline = np.median(ref)
    draw(fig[row, 0], ch, round(pre * FS), 0, 30)
    raw = draw(fig[row, 1], ch, center, -15, 15, label="selected channel")
    for c, name in others:
        draw(fig[row, 1], c, center, -15, 15, label=name, alpha=.65)
    if others:
        fig[row, 1].legend(fontsize=8, loc="lower right")
    draw(fig[row, 2], ch, center, -.6, 1.4, marker=".", ms=1.8)
    for ax in fig[row, :]:
        ax.set_ylim(-5.5, 5.7)
        ax.set_ylabel("Raw V (V)")
    for ax in fig[row, 1:]:
        ax.axvline(0, lw=.75, color="0.5")
    fig[row, 0].set_title(f"{title} / reference at {pre:g} s", loc="left")
    fig[row, 1].set_title(f"Anomaly around {center / FS:.6f} s")
    fig[row, 2].set_title("Same anomaly, enlarged in time")
    draw(details[row, 0], ch, round(pre * FS), 0, 1.4, baseline, 1000)
    draw(details[row, 1], ch, center, -1.6, -.2, baseline, 1000)
    draw(details[row, 2], ch, center, 1.5, 2.9, baseline, 1000)
    details[row, 0].set_title(title, loc="left")
    for ax in details[row]:
        ax.set_ylabel("V - reference (mV)")
    neg = raw < baseline - .5
    edges = np.flatnonzero(np.diff(np.r_[False, neg, False]))
    widths = (edges[1::2] - edges[::2]) / FS * 1e6
    print(title, f"raw min/max={raw.min():.4f}/{raw.max():.4f} V",
          f"ref min/max={ref.min():.4f}/{ref.max():.4f} V",
          f"30 ms down runs={len(widths)}", f"widths us={np.round(widths[:20], 1)}",
          f"before/after={ch[center-3:center+5].round(4)}", flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"axes.grid": True, "grid.alpha": .2, "path.simplify": False})
    fig, axs = plt.subplots(5, 3, figsize=(15, 13), layout="constrained")
    detail, zoom = plt.subplots(5, 3, figsize=(15, 13), layout="constrained")
    inv = pd.read_csv(ROOT / "analysis/sea_angle_20261130/inventory_qc.csv")
    for row, (dev, beta, num) in enumerate([("TC1", 90, 12), ("TC2", 45, 9)]):
        files = inv[(inv.device == dev) & (inv.beta == beta) & (inv.distance == 1.6) & ~inv.blank]
        file = files.sort_values("tag").iloc[2]
        with channels(file.path) as ch:
            c = ch[num-1]
            k = pick(c, 5.5, 7.7, np.median(segment(c, 1., 1.1)), True)
            print(file.tag)
            inspect(axs, zoom, row, f"Sea {dev} {beta} deg CH{num}", c, 1., k)
    pump = next(Path("E:/Lab/raw/9.21/111").glob("20260921104403*.tdms"))
    with channels(pump) as ch:
        c = ch[3]
        b = np.median(segment(c, 12, 12.1))
        for row, t, state in [(2, 49, "RUN"), (3, 105, "post-STOP")]:
            k = pick(c, t, t+.1, b, True, longest=state == "post-STOP")
            inspect(axs, zoom, row, f"Pump TC2 CH4 {state}", c, 12., k)
    e = pd.read_csv(ROOT / "experiments/202611_tank_e/array_events.csv").iloc[0]
    path = Path("D:/Lab/raw/透明器件") / e.path
    with channels(path) as ch:
        c = ch[1]
        k = pick(c, e.t_s-.005, e.t_s+.005, 0, False)
        inspect(axs, zoom, 4, "Tank TC1 15 kV CH2", c, e.t_s-.1, k,
                [(ch[0], "CH1"), (ch[2], "CH3")])
    for ax in axs[-1]:
        ax.set_xlabel("Time from reference or selected edge (ms)")
    for ax, title in zip(zoom[0], ["Reference", "Before selected edge", "After selected edge"]):
        ax.set_title(title, loc="right", fontsize=9)
    for ax in zoom[-1]:
        ax.set_xlabel("Time from reference or selected edge (ms)")
    fig.suptitle("Raw samples at 400 kSa/s | identical voltage axes")
    detail.suptitle("Local detail | same reference subtracted, independently scaled axes")
    fig.savefig(OUT / "raw_overview.png", dpi=155)
    detail.savefig(OUT / "raw_detail.png", dpi=155)


if __name__ == "__main__":
    main()
