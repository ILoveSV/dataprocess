"""Compare voltage drop and broadband RMS for the four TC2 rotation groups."""
import numpy as np
import pandas as pd
from matplotlib.colors import LogNorm, Normalize

from right_front_array import CH, DEST, OUT
from shape_plots import plt


def main():
    ff = pd.read_csv(OUT / "per_record.csv", dtype={"tag": str})
    ff = ff[(ff.distance == 1.6) & ~ff.blank]
    assert ff.groupby("beta").size().to_dict() == {0: 5, 45: 5, 90: 5, 180: 5}
    rows = []
    for r in ff.itertuples():
        assert r.reference == "CH8_DC"
        with np.load(DEST / "cache" / f"{r.tag}.npz") as z:
            dc, rms = (z[k] * 1000 for k in ("dc", "rms"))
        t0 = np.arange(len(dc)) / 10
        pre = (t0 >= max(.6, r.edge1 - 2.8) - 1e-9) & (t0 + .1 <= r.edge1 - .65 + 1e-9)
        mid = (t0 >= r.edge1 + .65 - 1e-9) & (t0 + .1 <= r.edge2 - .65 + 1e-9)
        assert pre.sum() >= 8 and mid.sum() == r.n_middle
        baseline = np.median(dc[pre], axis=0)
        drop = np.maximum(0, baseline - np.quantile(dc[mid], .1, axis=0))
        hi_rms = np.quantile(rms[mid], .9, axis=0)
        pre_rms = np.quantile(rms[pre], .9, axis=0)
        for i, ch in enumerate(CH):
            rows.append(dict(tag=r.tag, beta=r.beta, ch=ch, drop_p90_mV=drop[i],
                             rms_p90_mV=hi_rms[i], rms_pre_p90_mV=pre_rms[i],
                             rms_p90_change_db=20*np.log10(hi_rms[i]/pre_rms[i]), n_mid=int(mid.sum())))
    df = pd.DataFrame(rows)
    cols = ["drop_p90_mV", "rms_p90_mV"]
    summary = df.groupby(["beta", "ch"])[cols].median()
    df.to_csv(OUT / "drop_strength_by_record.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(OUT / "drop_strength_by_angle.csv", encoding="utf-8-sig")
    fig, axes = plt.subplots(2, 1, figsize=(12.5, 6.3), layout="constrained")
    for ax, col, title in zip(axes, cols, ("A  窗均值向下偏移强度", "B  窗内去均值 RMS 强度")):
        grid = summary[col].unstack()
        values = grid.to_numpy()
        norm = LogNorm(vmin=.01, vmax=10000)
        im = ax.imshow(np.maximum(values, .01), aspect="auto", cmap="YlGnBu", norm=norm)
        ax.set(xticks=range(len(CH)), xticklabels=["CH8*" if c == 8 else f"CH{c}" for c in CH],
               yticks=range(len(grid)), yticklabels=[f"{b}°" for b in grid.index], ylabel="β")
        ax.set_title(title, loc="left", fontsize=12)
        for i, row in enumerate(values):
            for j, v in enumerate(row):
                s = f"{v:,.0f}" if v >= 100 else f"{v:.1f}" if v >= 1 else f"{v:.2f}"
                ax.text(j, i, s, ha="center", va="center", fontsize=9, color="white" if norm(max(.01,v))>.71 else "#172630")
        fig.colorbar(im, ax=ax, label="mV（对数色标）", shrink=.83)
    fig.suptitle("TC2 右前方旋转 | 16 V、1.6 m | 每角度 5 条", fontsize=16)
    fig.supxlabel("0.1 s 窗，先在每条记录的第一段激励内取 P90，再取 5 条记录的中位数。CH8* 是时标参考。")
    fig.savefig(OUT / "angle_drop_strength.png", dpi=175)
    plt.close(fig)
    for col in cols:
        print(summary[col].unstack().round(2).to_string())
    draw_rms(df)


def draw_rms(df):
    cols = ["rms_p90_mV", "rms_p90_change_db"]
    stats = df.groupby(["beta", "ch"])[cols].median()
    stats.to_csv(OUT / "rms_only_by_angle.csv", encoding="utf-8-sig")
    fig, axes = plt.subplots(2, 1, figsize=(12.5, 6.2), layout="constrained")
    titles = ["A  激励段窗内 RMS（mV）", "B  同一通道相对激励前的窗内 RMS 变化（dB）"]
    for k, (ax, col, title) in enumerate(zip(axes, cols, titles)):
        grid = stats[col].unstack()
        values = grid.to_numpy()
        # Clip color at +6 dB in B to resolve small changes; numbers remain exact to display precision.
        norm = Normalize(vmin=0, vmax=6, clip=True) if k else LogNorm(vmin=4, vmax=5000, clip=True)
        im = ax.imshow(values, cmap="Reds", norm=norm, aspect="auto")
        ax.grid(False)
        ax.set(xticks=range(len(CH)), xticklabels=["CH8*" if c == 8 else f"CH{c}" for c in CH],
               yticks=range(len(grid)), yticklabels=[f"{b}°" for b in grid.index], ylabel="β")
        ax.set_title(title, loc="left", fontsize=12)
        for i, row in enumerate(values):
            for j, v in enumerate(row):
                label = f"{v:+.1f}" if k else f"{v:,.0f}" if v >= 100 else f"{v:.1f}"
                ax.text(j, i, label, ha="center", va="center", fontsize=9,
                        color="white" if norm(v) > .63 else "#40201f")
        fig.colorbar(im, ax=ax, shrink=.82, extend="max" if k else "neither",
                     label="dB（6 dB 以上同色）" if k else "mV（对数色标）")
    fig.suptitle("TC2 右前方旋转 | 16 V、1.6 m | 窗内 RMS", fontsize=16)
    fig.supxlabel("0.1 s 窗；每条记录在激励前和第一段激励内分别取 RMS 的 P90，每角度汇总 5 条记录。CH8* 为时标参考。")
    fig.savefig(OUT / "angle_rms_red.png", dpi=175)
    plt.close(fig)


if __name__ == "__main__":
    main()
