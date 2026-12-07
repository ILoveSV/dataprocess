"""Compare pump and elapsed-time stop controls before and after comb removal."""

import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.signal import welch

from audit_comb_retention_and_boundaries import FS, ROOT, comb_clip, load_v2
from pump_run_moments_energy import BANDS

OUT = ROOT / "analysis/pump_comb_audit_20261130"
META = ROOT / "experiments/20261112_pump"
CHANNELS = (5, 6, 7)
FEATURES = {**BANDS, "10250_1011Hz": (9745, 10755)}
BRANCHES = ("raw", "comb_model", "residual")


def run_file(row):
    case, path = row["case"], Path(row["source"])
    duration = row["duration_s"]
    bad = set(map(int, row["suspect"].split(";")))
    assert not bad.intersection(CHANNELS)
    intervals = pd.read_csv(META / "state_intervals.csv").query("case == @case")
    times = [(float(t), "grid") for t in np.arange(2.5, duration - .6, 5)]
    for a, b, state in intervals[["start_s", "end_s", "state"]].itertuples(index=False, name=None):
        if state.startswith("RUN") and not any(a + .6 <= t <= b - .6 for t, _ in times):
            if b - a >= 1.2:
                times.append(((a + b) / 2, "extra"))
    v2 = load_v2()
    records = []
    for t, sampling in sorted(times):
        start = round(t - .6, 3)
        states = intervals.loc[(intervals.start_s <= start + 1e-9) &
                               (intervals.end_s >= start + 1.2 - 1e-9), "state"]
        state = states.iloc[0] if not states.empty else "TRANSITION"
        x, r, failures, resets = comb_clip(v2, "pump", path, start, 1.2, CHANNELS)
        y = np.stack((x, x - r, r))[:, :, 40000:-40000]
        f, psd = welch(y, fs=FS, nperseg=40000, axis=-1)
        for feature, (lo, hi) in FEATURES.items():
            idx = (lo <= f) & (f <= hi)
            p = 10 * psd[:, :, idx].sum(axis=-1)
            for i, ch in enumerate(CHANNELS):
                raw, model, residual = p[:, i]
                records.append(dict(case=case, ch=ch, center_s=t, sampling=sampling, state=state,
                                    feature=feature, comb_check_failed=ch in failures, resets=len(resets),
                                    raw=raw, comb_model=model, residual=residual,
                                    cross_term=raw-model-residual))
    result = pd.DataFrame(records)
    result.to_csv(OUT / f"{case}.csv", index=False)
    print(case, len(times), "clips", flush=True)


def summarize():
    files = pd.read_csv(META / "inventory.csv").case
    d = pd.concat([pd.read_csv(OUT / f"{case}.csv") for case in files], ignore_index=True)
    ref = d[d.center_s.isin([7.5, 12.5]) & d.state.eq("STOP") & ~d.comb_check_failed]
    keys = ["case", "ch", "feature"]
    stats = ref.groupby(keys)[list(BRANCHES)].agg(["median", "count"])
    assert len(stats) == len(files) * len(CHANNELS) * len(FEATURES)
    assert stats.xs("count", axis=1, level=1).eq(2).all().all()
    base = stats.xs("median", axis=1, level=1).add_suffix("_ref")
    d = d.join(base, on=keys, validate="many_to_one")
    for b in BRANCHES:
        d[b+"_db"] = 10 * np.log10(d[b] / d[b+"_ref"])
    d["model_fraction"] = d.comb_model / d.raw
    d["cross_fraction"] = d.cross_term / d.raw
    d.to_csv(OUT / "windows.csv", index=False)

    clean = d[~d.comb_check_failed].copy()
    db = [b+"_db" for b in BRANCHES]
    valid = clean[clean.state.ne("TRANSITION") & (clean.center_s >= 15)]
    valid.groupby(keys + ["state"])[db+["model_fraction", "cross_fraction"]].agg(["median", "size"]).to_csv(
        OUT / "state_summary.csv")
    interval_rows = []
    power = [*BRANCHES, "cross_term"]
    ref_mean = ref.groupby(keys)[power].mean()
    for q in pd.read_csv(META / "state_intervals.csv").itertuples():
        if q.state == "TRANSITION":
            continue
        subset = clean[clean.case.eq(q.case) & clean.state.eq(q.state) &
                       clean.center_s.between(q.start_s, q.end_s, inclusive="left")]
        groups = subset.groupby(keys)
        summary = groups[db].median().join(groups.size().rename("windows"))
        delta = groups[power].mean().subtract(ref_mean.loc[summary.index])
        assert np.allclose(delta.raw, delta.comb_model + delta.residual + delta.cross_term,
                           atol=1e-18, rtol=1e-7)
        summary = summary.join(delta.divide(ref_mean.loc[summary.index, "raw"], axis=0)
                               .mul(100).add_prefix("change_pct_raw_ref_"))
        interval_rows.append(summary.reset_index().assign(state=q.state, start_s=q.start_s, end_s=q.end_s))
    pd.concat(interval_rows).to_csv(OUT / "interval_summary.csv", index=False)
    run = valid[valid.state.str.startswith("RUN") & valid.sampling.eq("grid")].copy()
    run["control"] = "back" + run.case.str[0]
    control = valid[valid.case.str.startswith("back")].rename(columns={"case": "control"})
    join_keys = ["control", "ch", "feature", "center_s"]
    matched = run.merge(control[join_keys+db], on=join_keys, suffixes=("", "_stop"), validate="one_to_one")
    for col in db:
        matched[col+"_minus_stop"] = matched[col] - matched[col+"_stop"]
    matched.to_csv(OUT / "elapsed_matched.csv", index=False)
    matched.groupby(keys)[db+[c+"_stop" for c in db]+[c+"_minus_stop" for c in db]].median().to_csv(
        OUT / "elapsed_summary.csv")
    plot(clean)


def plot(d):
    from shape_plots import plt

    fig, ax = plt.subplots(3, 3, figsize=(14.4, 8.6), layout="constrained", sharex="col")
    fig.suptitle("11.12 TC2 水泵：同样的窄带或频带变化，去梳后是否仍跟启停走？", fontsize=14)
    comparisons = [
        ("4m1", "back4", "80_200k", "4 m · CH5 · 80–200 kHz"),
        ("4m1", "back4", "117497_311Hz", "4 m · CH5 · 117.497 kHz 邻域"),
        ("3m1", "back3", "10250_1011Hz", "3 m · CH6 · 10.25 kHz 邻域"),
    ]
    schedules = pd.read_csv(META / "state_intervals.csv")
    for j, (run, stop, feat, title) in enumerate(comparisons):
        ch = 6 if j == 2 else 5
        dataset = d[(d.feature == feat) & (d.ch == ch)]
        times = schedules[schedules.case.eq(run)]
        end = float(times.end_s.max())
        for i, (b, label) in enumerate(zip(BRANCHES, ("原始", "拟合周期", "去梳残差"))):
            a = ax[i, j]
            for q in times.itertuples():
                if q.state.startswith("RUN"):
                    a.axvspan(q.start_s, q.end_s, color="#B2DAD2" if q.state == "RUN50" else "#E6CF99",
                              alpha=.44, lw=0)
            for name, color, desc in [(run, "#126660", "启停记录"), (stop, "#A34D29", "全程停机")]:
                sel = dataset[dataset.case.eq(name) & (dataset.center_s <= end)].sort_values("center_s")
                a.plot(sel.center_s, sel[b+"_db"], ".-", lw=1.1, color=color, label=desc)
            a.axhline(0, color="#5B6472", alpha=.38, lw=.8)
            if i == 0:
                a.set_title(title)
            a.set_ylabel(label + " Δ功率 (dB)")
    ax[0, 0].legend(loc="best", frameon=False)
    fig.supxlabel("采集经过时间 (s)   |   青色：稳定 RUN50；黄色：稳定 RUN30。各格独立纵轴，相对本文件开头停机参考。",
                  fontsize=10)
    fig.savefig(OUT / "pump_comb_comparison.png", dpi=170, bbox_inches="tight")
    plt.close(fig)


def plot_waveform_example():
    from shape_plots import plt

    meta = pd.read_csv(META / "inventory.csv").set_index("case").loc["4m1"]
    path = Path(meta.source)
    v2 = load_v2()
    fig = plt.figure(figsize=(12, 8.4), layout="constrained")
    grid = fig.add_gridspec(3, 2, height_ratios=[1, 1, 1.4])
    fig.suptitle("11.12 水泵 · TC2 · 4 m CH5 | 看去掉了什么，再看残差是否跟启停走", fontsize=14)
    before, after = [], []
    for col, (t, name) in enumerate(((62.5, "中途通电停机"), (32.5, "第一次 50 Hz 运行"))):
        raw, residual, failures, _ = comb_clip(v2, "pump", path, t-.6, 1.2, CHANNELS)
        ch_index = CHANNELS.index(5)
        assert 5 not in failures
        n = round(.599 * FS) + np.arange(800)
        ms = (np.arange(len(n)) - len(n)/2) / FS * 1000
        x, r = raw[ch_index, n] * 1e3, residual[ch_index, n] * 1e3
        a = fig.add_subplot(grid[0, col], sharey=before[0] if before else None)
        b = fig.add_subplot(grid[1, col], sharex=a, sharey=after[0] if after else None)
        before.append(a)
        after.append(b)
        a.plot(ms, x, color="#545F6F", lw=1.05, label="原始（去常数中位数）")
        a.plot(ms, x-r, color="#B65821", lw=.85, ls="--", label="拟合周期")
        b.plot(ms, r, color="#13746C", lw=.95)
        a.set(title=f"{name} · {t:g} s 附近（2 ms）")
        b.set(xlabel="相对片段中心 (ms)")
        a.tick_params(labelbottom=False)
    before[0].set_ylabel("电压 (mV)")
    after[0].set_ylabel("去梳残差 (mV)")
    before[0].legend(frameon=False, loc="upper right", fontsize=8)

    a = fig.add_subplot(grid[2, :])
    schedules = pd.read_csv(META / "state_intervals.csv").query("case=='4m1'")
    for row in schedules.itertuples():
        if row.state.startswith("RUN"):
            a.axvspan(row.start_s, row.end_s, color="#B2DAD2" if row.state == "RUN50" else "#E6CF99",
                      alpha=.45, lw=0)
    end = schedules.end_s.max()
    d = pd.read_csv(OUT / "windows.csv").query("ch==5 and feature=='80_200k' and not comb_check_failed")
    for case, name, color in (("4m1", "启停记录", "#13746C"), ("back4", "同距离全程停机", "#B65821")):
        s = d[d.case.eq(case) & d.center_s.le(end)].sort_values("center_s")
        a.plot(s.center_s, s.residual_db, "o-", lw=1.2, ms=3.8, color=color, label=name)
    for t in (32.5, 62.5):
        a.axvline(t, color="#596674", linewidth=.85, linestyle=":")
    a.axhline(0, color="#596674", linewidth=.8, alpha=.45)
    a.set(title="全记录：仅去梳残差的 80–200 kHz 带功率",
          ylabel="相对开头停机 (dB)",
          xlabel="采集经过时间 (s)   |   青：稳定 RUN50；黄：稳定 RUN30；虚线：上方短时图的取样位置")
    a.legend(frameon=False, loc="upper left", ncol=2, fontsize=9)
    fig.savefig(OUT / "pump_ch05_comb_waveform_and_power.png", dpi=170)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if sys.argv[1:] == ["--plot-waveform"]:
        plot_waveform_example()
        return
    if sys.argv[1:] != ["--summarize"]:
        records = pd.read_csv(META / "inventory.csv").to_dict("records")
        with ProcessPoolExecutor(max_workers=int(os.getenv("PUMP_COMB_WORKERS", "3"))) as executor:
            list(executor.map(run_file, records))
    summarize()


if __name__ == "__main__":
    main()
