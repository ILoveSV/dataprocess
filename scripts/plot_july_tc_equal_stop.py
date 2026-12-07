"""Export the July STOP records, then compare equal-length shape plots."""
from pathlib import Path

from plot_early_tc_shape_pair import (
    OUT, draw_row, export, folder_info, plt, read_windows,
)
from shape_preprocess import FS, WINDOW

DEST = Path("D:/Lab/results/july_pump_equal_stop")
RECORDS = [
    ("TC1 CH1", "26.7.31/tc1/VFDbackground", "TC1_20260731_STOP", "1855C19", "#147883"),
    ("TC2 CH1", "26.7.31/tc2/VFDbackground", "TC2_20260731_STOP", "1B5105D", "#a45327"),
]


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    inputs = [folder_info(rel, chassis) for _, rel, _, chassis, _ in RECORDS]
    windows = min(total // WINDOW for _, total in inputs)
    duration = windows * WINDOW / FS
    fig, axes = plt.subplots(2, 6, figsize=(19, 6), layout="constrained")
    for row, (title, _, key, _, color), (info, total) in zip(axes, RECORDS, inputs):
        path = DEST / f"{key}.csv"
        if not path.exists():
            export(info, path)
        means, rms = read_windows(path, total)
        draw_row(row, means[:windows], rms[:windows], title, color)
        row[0].set_xlim(0, duration)
        row[5].set_xlim(0, duration)
        print(f"{path}: {total:,} rows verified, {total / FS:.6f} s; plotted {windows} windows", flush=True)
    fig.suptitle("7 月 31 日水泵对照 | 通电停机 | TC1 与 TC2 等时长", fontsize=16)
    fig.supxlabel(
        f"两份完整 CSV 分别保存；各取文件内 0–{duration:g} s，{windows} 个 0.1 s 窗。"
        "各面板独立自动缩放，区间内极端点不省略。\n"
        "同日先后采集；文件内时间不代表同步时刻。",
        fontsize=9,
    )
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / "july_tc_pump_stop_equal.png", dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    main()
