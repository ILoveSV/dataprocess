"""Full-record original voltage comparison, with extrema-preserving display."""
import argparse
import json

import numpy as np
import pandas as pd
from nptdms import TdmsFile

from lab_raw_paths import resolve_raw_file
from right_front_array import OUT
from shape_plots import plt


def draw(records, title, subtitle, output, *, means=False):
    fig, axes = plt.subplots(12, len(records), figsize=(5+3*len(records), 18), sharex=True, sharey="row")
    fig.subplots_adjust(left=.09, right=.987, top=.935, bottom=.057, hspace=.16, wspace=.09)
    duration = 0.
    for col, ((label, path, seconds, edges), color) in enumerate(zip(records, ("#216a83", "#83523e", "#544782"))):
        duration = max(duration, seconds)
        axes[0, col].set_title(label, fontsize=13, pad=10)
        with TdmsFile.read(resolve_raw_file(path)) as td:
            channels = td.groups()[0].channels()
            assert len(channels) == 12
            for i, channel in enumerate(channels):
                ax = axes[i, col]
                x = channel[:]
                dt = channel.properties["wf_increment"]
                if means:
                    width = round(.1/dt)
                    n = len(x)//width
                    t = (np.arange(n)+.5)*width*dt
                    ax.plot(t, x[:n*width].reshape(n,width).mean(axis=1), color=color, lw=.85)
                else:
                    width = round(.002/dt)
                    start = np.arange(0, len(x), width)
                    t = (start + .5 * np.minimum(width, len(x)-start)) * dt
                    lo = np.minimum.reduceat(x, start)
                    hi = np.maximum.reduceat(x, start)
                    assert lo.min() == x.min() and hi.max() == x.max()
                    ax.fill_between(t, lo, hi, color=color, alpha=.48, linewidth=0)
                    ax.plot(t, lo, color=color, lw=.35)
                    ax.plot(t, hi, color=color, lw=.35)
                if edges:
                    ax.axvspan(*edges, color="#c9a257", alpha=.12, lw=0, zorder=0)
                    for edge in edges:
                        ax.axvline(edge, color="#876b3c", alpha=.7, ls=":", lw=.7)
                if col == 0:
                    ax.set_ylabel(f"CH{i+1:02}\n电压 (V)", fontsize=9)
                    ax.ticklabel_format(axis="y", useOffset=False, style="plain")
                    ax.locator_params(axis="y", nbins=4)
    axes[-1,0].set_xlim(0, duration)
    fig.suptitle(title, fontsize=18, y=.978)
    fig.supxlabel(subtitle, y=.025)
    note = ("每 0.1 s 非重叠完整窗取原始电压均值，时间戳为窗中心；不减基线。"
            if means else "显示每 2 ms 原始采样的最小值与最大值；不做均值、滤波或去趋势。")
    fig.text(.5, .009, note, ha="center")
    fig.savefig(output, dpi=170)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nov20", action="store_true")
    parser.add_argument("--means", action="store_true")
    args = parser.parse_args()
    metric = "0.1 s 窗均值电压" if args.means else "原始电压"
    suffix = "mean_100ms" if args.means else "raw"
    if args.nov20:
        base = OUT.parent/"battery_20261120"
        inventory = {r["tag"]: r for r in json.loads((base/"inventory.json").read_text("utf8"))}
        tags = [("正面","151736"), ("侧面","154226")]
        records = []
        for label, tag in tags:
            r = inventory[tag]
            path = resolve_raw_file(r["source"])
            if not path.is_file():
                from lab_raw_paths import SEA_RAW
                path, = (SEA_RAW/"2026-11-20_正面侧面").rglob(path.name)
            records.append((f"{label} | {tag}",path,r["duration_s"],()))
        draw(records, f"11 月 20 日电池标定 | TC2、2 m | 12 通道{metric}",
             "文件内时间 (s)   |   两条约 20 s 的通断记录；同一行共用纵轴",
             base/f"front_side_{suffix}_time_grid.png", means=args.means)
    else:
        rows = pd.read_csv(OUT/"per_record.csv", dtype={"tag": str})
        eligible = rows[(rows.distance == 1.6) & ~rows.blank]
        picks = [eligible[eligible.beta == b].sort_values("tag").iloc[2] for b in (45,90,180)]
        records = [(f"β = {r.beta}°  |  {r.tag[-6:]}", r.source, r.seconds, (r.edge1,r.edge2)) for r in picks]
        draw(records, f"TC2 右前方 | 16 V、1.6 m | 12 通道{metric}时域对照",
             "文件内时间 (s)   |   每角度第 3 条；同一行共用纵轴；阴影为 CH8 定位的第一段激励",
             OUT/f"angle_45_90_180_{suffix}_time_grid.png", means=args.means)


if __name__ == "__main__":
    main()
