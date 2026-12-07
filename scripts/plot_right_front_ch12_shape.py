"""Plot the standard six-panel shape diagnostics for two CH12 records."""
import numpy as np
import pandas as pd

from right_front_array import DEST, OUT
from shape_plots import draw_row, plt


def main():
    records = pd.read_csv(OUT / "per_record.csv").set_index("tag")
    fig, axes = plt.subplots(2, 6, figsize=(19, 6.1), layout="constrained")
    for row, tag, color in zip(axes, (20261125142458, 20261125153605), ("#176986", "#805844")):
        record = records.loc[tag]
        with np.load(DEST / "cache" / f"{tag}.npz") as z:
            dc, rms = (z[k][:, 11] * 1000 for k in ("dc", "rms"))
        draw_row(row, dc, rms, f"β={record.beta}° | {str(tag)[-6:]}", color)
        for i in (0, 5):
            row[i].axvspan(record.edge1, record.edge2, color=color, alpha=.13)
            for edge in (record.edge1, record.edge2):
                row[i].axvline(edge, color=color, ls=":", lw=.85)
    fig.suptitle("TC2 CH12 六联图  |  16 V、1.6 m  |  上：明显下冲；下：无伏级下冲", fontsize=17)
    fig.supxlabel("全文件、0.1 s 非重叠窗口，保留全部完整窗口；阴影为第一段 CH8 参考激励区间。两行纵轴分别自适应。")
    fig.savefig(OUT / "ch12_shape_six_panel.png", dpi=175)
    plt.close(fig)


if __name__ == "__main__":
    main()
