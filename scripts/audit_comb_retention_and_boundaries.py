"""Read-only audit of external v2 comb removal and actual TDMS joins."""

from pathlib import Path
import sys
from types import ModuleType
from zipfile import ZipFile

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.signal import welch

from audit_battery_comb_phase_break import locate_break, raw_blocks
from sjq_signal_audit import OUT as SJQ, RAW as SJQ_RAW

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis/comb_retention_boundary_audit"
FS = 400000
CHANNELS = (1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12)
TC2_ORDINARY = tuple(c for c in CHANNELS if c != 11)
BRANCHES = ("raw", "comb", "comb_common")
BAT = ROOT / "analysis/battery_20261120"
TANK = ROOT / "experiments/202611_tank_e"


def load_v2():
    zpath, = (ROOT / "otherprompts").glob("TC2*.zip")
    with ZipFile(zpath) as z:
        name, = [n for n in z.namelist() if n.endswith("/process_one_file.py")]
        source = z.read(name)
    mod = ModuleType("external_comb_v2")
    sys.modules[mod.__name__] = mod
    exec(compile(source.decode("utf-8-sig"), name, "exec"), mod.__dict__)
    return mod


def cases():
    roots = Path("D:/Lab/raw")
    files = {p.name: p for p in (roots / "海试样件/TC2-电池电源标定").rglob("*.tdms")}
    edges = pd.read_csv(BAT / "ch8_triggered_stack/edges.csv", dtype={"tag": str})
    for tag in ("151237", "152806", "153706", "154256"):
        p, = [v for k, v in files.items() if k.startswith("20261120" + tag)]
        sel = edges[(edges.tag == tag) & edges.edge_used]
        for sign, data in sel.groupby("polarity"):
            yield "battery_high" if sign < 0 else "battery_low", p, float(data.time_s.iloc[0]) + 1.15, 1.2, 6, TC2_ORDINARY
    for tag in ("150341", "150823"):
        p, = [v for k, v in files.items() if k.startswith("20261120" + tag)]
        yield "battery_blank", p, 20., 1.8, 6, TC2_ORDINARY
    stop = pd.read_csv(ROOT / "experiments/20261112_pump/inventory.csv").set_index("case")
    for fold in sorted((roots / "raw/11.12").glob("back*")):
        p, = fold.glob("*.tdms")
        bad = set(map(int, stop.at[fold.name, "suspect"].split(";")))
        yield "pump_stop", p, 25., 1.8, 6, tuple(c for c in TC2_ORDINARY if c not in bad)
    records = pd.read_csv(TANK / "array_records.csv").drop_duplicates("filename").set_index("filename")
    events = pd.read_csv(TANK / "array_events.csv")
    pairs = pd.read_csv(ROOT / "analysis/receiver_response_model_20261127/tank_event_file_summary.csv")
    original = pairs[pairs.condition.eq("strong_event")].sort_values("file")
    for record in original.itertuples():
        center = float(events[events.filename.eq(record.file)].nlargest(1, "score").t_s.iloc[0])
        paired, = pairs[(pairs.event_file == record.file) & pairs.condition.eq("historical_pseudo")].file
        for name, label in ((record.file, "tank_event"), (paired, "tank_blank")):
            r = records.loc[name]
            good = set(map(int, r.channels.split(";")))
            yield label, roots / "透明器件" / r.path, center - .9, 1.8, None, tuple(c for c in CHANNELS if c in good and c != 12)


def nearest_ms(samples, joins):
    idx = np.searchsorted(joins, samples)
    return np.minimum(abs(samples - joins[np.clip(idx, 0, len(joins) - 1)]),
                      abs(samples - joins[np.clip(idx - 1, 0, len(joins) - 1)])) / (FS / 1000)


def boundaries():
    records = []
    for path in sorted(SJQ_RAW.rglob("*.tdms")):
        b, _, _ = raw_blocks(path)
        with np.load(SJQ / (path.stem + ".npz")) as z:
            cand = z["phase_events"][:, 0] * 400
        for s in cand:
            records.append(dict(dataset="SJQ_phase", file=path.name, time_s=s / FS,
                                **distances(s, b[1:-1])))
    raw = Path("D:/Lab/raw/透明器件")
    for name, group in pd.read_csv(TANK / "array_events.csv").groupby("filename"):
        path = raw / group.path.iloc[0]
        if not path.is_file():
            continue
        b, _, _ = raw_blocks(path)
        for r in group.itertuples():
            records.append(dict(dataset="tank_event_cluster", file=name, time_s=r.t_s,
                                score=r.score, **distances(round(r.t_s * FS), b[1:-1])))
    pd.DataFrame(records).to_csv(OUT / "boundary_comparison.csv", index=False)


def distances(s, b):
    return dict(actual_ms=nearest_ms(s, b),
                **{f"shift_{ms}_ms": nearest_ms(s, b + ms * 400) for ms in (25, 50, 75)})


def refine_sjq_boundaries():
    rows = []
    ch = np.array([0, 1, 2, 3, 5, 6, 7, 8, 9, 10])
    for path in sorted(SJQ_RAW.rglob("*.tdms")):
        b, _, _ = raw_blocks(path)
        b = b[1:-1]
        with np.load(SJQ / (path.stem + ".npz")) as z:
            events, freq = z["phase_events"][:, 0] * 400, z["metrics"][:, :, 2]
        with TdmsFile.open(path) as td:
            g, = td.groups()
            cs = g.channels()
            for s in events:
                join = int(b[np.argmin(abs(b - s))])
                first, last = join - 5000, join + 25000
                if first < 0 or last > len(cs[0]):
                    continue
                f = freq[min(join // 40000, len(freq) - 1), ch]
                raw = [cs[i][first:last] for i in ch]
                offset, ratio = locate_break(raw, f, first, join)
                shift, shifted_ratio = locate_break(raw, f, first, join + 20000)
                rows.append(dict(file=path.name, candidate_ms=s / 400, join_sample=join,
                                 fit_offset_samples=offset, fit_sse_ratio=ratio,
                                 shifted_offset_samples=shift, shifted_sse_ratio=shifted_ratio))
    pd.DataFrame(rows).to_csv(OUT / "sjq_sample_join_fit.csv", index=False)


def band_rms(x, ch):
    f, p = welch(x[ch], fs=FS, nperseg=40000)
    return np.sqrt(10 * p[(f >= 42200) & (f <= 42260)].sum()) * 1e6


def adjacent(x):
    return abs(np.diff(x, axis=1, prepend=x[:, :1])).reshape(x.shape[0], -1, 400).max(axis=-1)


def false_count(score, keep):
    hits = np.flatnonzero((score >= 5) & keep)
    return int(1 + np.sum(np.diff(hits) > 20)) if len(hits) else 0


def comb_clip(v2, kind, path, start, duration, channels):
    i = round(start * 1000) * 400
    size = round(duration * 1000) * 400
    with TdmsFile.open(path) as td:
        g, = td.groups()
        cs = g.channels()
        assert len(cs) == 12 and not td.file_status.incomplete_final_segment
        assert all(np.isclose(cs[c - 1].properties["wf_increment"] * FS, 1) for c in channels)
        raw = np.stack([cs[c - 1][i:i + size] for c in channels])
    assert raw.shape[1] == size and np.isfinite(raw).all()
    raw -= np.median(raw, axis=1, keepdims=True)
    p = v2.Params()
    candidates = {}
    refs = []
    for c, x in zip(channels, raw):
        # Anchor estimation excludes the water-tank event itself.
        src = x[:int(.55 * FS)] if kind.startswith("tank") else x
        f0, *_ = v2.estimate_f0(src, FS, p)
        refs.append(f0)
        candidates[c] = (v2.step_candidates(v2.demod_phase(x, f0, FS, p.step_demod_bw_hz), FS, p)
                         if np.isfinite(f0) else [])
    resets = [r["n"] for r in v2.fuse_steps(candidates, FS, p, len(channels))]
    out, failures = [], []
    for c, x, f0 in zip(channels, raw, refs):
        if not np.isfinite(f0):
            out.append(x)
            failures.append(c)
            continue
        r, _, _, _, _, note = v2.cancel_comb_safe(x, f0, FS, resets, p)
        out.append(r)
        if v2.robust_sigma(r) > .3 * np.std(x):
            failures.append(c)
    return raw, np.stack(out), failures, resets


def audit(v2, kind, path, start, duration, focus, channels, joins):
    i = round(start * 1000) * 400
    size = round(duration * 1000) * 400
    interior = joins[(joins > i) & (joins < i + size)]
    t = (i + (np.arange(size // 400) + .5) * 400) / FS
    raw, clean, failures, resets = comb_clip(v2, kind, path, start, duration, channels)
    common = clean - v2.loo_median(clean)
    original_q = np.quantile(adjacent(raw)[:,100:490], .99, axis=1)
    eval_keep = (np.arange(len(t)) >= 500) & (np.arange(len(t)) < len(t) - 100)
    join_keep = nearest_ms(t * FS, joins) > 1
    center = abs(t - (start + .9)) <= .005
    rows = []
    for branch, y in zip(BRANCHES, (raw, clean, common)):
        dif = adjacent(y)
        q = np.quantile(dif[:,100:490], .99, axis=1)
        score = np.sort(dif / np.maximum(q[:, None], 1e-12), axis=0)[-3]
        raw_scale = np.sort(dif / np.maximum(original_q[:, None], 1e-12), axis=0)[-3]
        j = np.flatnonzero(center)[np.argmax(score[center])] if kind.startswith("tank") else None
        rows.append(dict(case=kind, file=path.name, start_s=start, duration_s=duration, branch=branch,
                         channels=len(channels), failed=";".join(map(str,failures)), resets=len(resets),
                         focus_comb_failed=focus in failures, tdms_internal_joins=len(interior),
                         rms_uv=band_rms(y[:,40000:-40000], channels.index(focus)) if focus else None,
                         std_mv=np.median(np.std(y[:,40000:-40000], axis=1))*1000,
                         event_score=score[j] if j is not None else None,
                         event_channels=int(np.sum(dif[:,j]>=5*q)) if j is not None else None,
                         event_median_step_v=np.median(dif[:,center].max(axis=1)) if j is not None else None,
                         event_score_excluding_join=np.max(score[center & join_keep],initial=0) if j is not None else None,
                         extra_raw_scale=false_count(raw_scale, eval_keep),
                         extra_adapted=false_count(score, eval_keep),
                         extra_excluding_join=false_count(score, eval_keep & join_keep),
                         exposure_s=eval_keep.sum()/1000, exposure_excluding_join_s=(eval_keep & join_keep).sum()/1000))
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    boundaries()
    v2 = load_v2()
    joins = {}
    rows = []
    for kind, path, start, duration, focus, channels in cases():
        if path not in joins:
            b, _, _ = raw_blocks(path)
            joins[path] = b[1:-1]
        rows.extend(audit(v2, kind, path, start, duration, focus, channels, joins[path]))
        pd.DataFrame(rows).to_csv(OUT / "comb_clips.csv", index=False)
        print(kind, path.name, start, flush=True)


def plot_results():
    from shape_plots import plt

    data = pd.read_csv(OUT / "comb_clips.csv")
    edges = pd.read_csv(OUT / "boundary_comparison.csv")
    bat = data[data.case.isin(["battery_high", "battery_low"])].pivot(
        index="file", columns=["branch", "case"], values="rms_uv")
    tank = data[data.case.eq("tank_event")].pivot(
        index="file", columns="branch", values="event_median_step_v")
    assert len(bat) == 4 and len(tank) == 8
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.4), layout="constrained")
    labels = ["原始", "去梳", "去梳再扣共模"]
    for ax, fabric in zip(axes, [bat, tank]):
        ax.set_xticks(range(len(labels)), labels)
        ax.grid(axis="x", visible=False)
    for _, row in bat.iterrows():
        vals = [row[(k, "battery_high")] - row[(k, "battery_low")] for k in BRANCHES]
        axes[0].plot(labels, vals, "o-", lw=1.4, color="#157E83", alpha=.78)
    axes[0].set(title="电池 CH6：已知弱响应", ylabel="42.23 kHz 高低平台 RMS 差 (µV)", ylim=(0, None))
    for _, row in tank.iterrows():
        axes[1].plot(labels, row[list(BRANCHES)], "o-", lw=1.4, color="#A64726", alpha=.65)
    axes[1].set(title="水塔：已知强事件", ylabel="相邻样点最大跳变的通道中位数 (V)")
    axes[1].set_yscale("log")
    ax = axes[2]
    cols = ["actual_ms", "shift_25_ms", "shift_50_ms", "shift_75_ms"]
    for kind, text, color in [("SJQ_phase", "SJQ 相位候选", "#157E83"),
                              ("tank_event_cluster", "水塔历史强事件簇", "#A64726")]:
        q = edges[edges.dataset.eq(kind)]
        ax.plot(range(4), 100 * (q[cols] <= 1).mean(), "o-", label=text, color=color)
    ax.set(title="实际块边界 vs 移位对照", ylabel="距边界 ≤1 ms 的比例 (%)",
           xticks=range(4), xticklabels=["实际", "+25 ms", "+50 ms", "+75 ms"], ylim=(-5, 110))
    ax.legend(frameon=False)
    fig.savefig(OUT / "retention_and_boundaries.png", dpi=180)
    plt.close(fig)


def plot_battery_example():
    from shape_plots import plt

    v2 = load_v2()
    clips = {}
    band = {}
    for kind, path, start, duration, focus, channels in cases():
        if not kind.startswith("battery_") or "20261120151237" not in path.name:
            continue
        raw, clean, failures, _ = comb_clip(v2, kind, path, start, duration, channels)
        assert focus not in failures
        ix = channels.index(focus)
        clips[kind] = (raw[ix], clean[ix])
        band[kind] = [band_rms(y[:, 40000:-40000], ix) for y in (raw, clean)]
        print(kind, path.name, start, band[kind], flush=True)
    fig, axes = plt.subplots(2, 2, figsize=(12.8, 7.8), layout="constrained")
    fig.suptitle("11.20 TC2 电池标定 | CH6 去梳前后（同一记录 15:12:37）", fontsize=15)
    raw, clean = clips["battery_high"]
    n = np.arange(200000, 200800)
    ms = (n - n[0]) / FS * 1000
    gray, teal, amber = "#596674", "#00766F", "#B65D14"
    axes[0, 0].plot(ms, raw[n] * 1e3, lw=1, color=gray, label="原始")
    axes[0, 0].plot(ms, clean[n] * 1e3, lw=1, color=teal, label="去梳")
    axes[0, 0].set(title="A. 高平台 2 ms 波形：同一纵轴", xlabel="片段内相对时间 (ms)", ylabel="电压 (mV)")
    axes[0, 0].legend(frameon=False)
    axes[0, 1].plot(ms, clean[n] * 1e3, lw=1, color=teal)
    axes[0, 1].set(title="B. 同一段去梳残差：纵轴放大", xlabel="片段内相对时间 (ms)", ylabel="残差电压 (mV)")
    for kind, color, label in [("battery_high", teal, "高平台"), ("battery_low", amber, "低平台")]:
        for k, x in enumerate(clips[kind]):
            f, p = welch(x[40000:-40000], fs=FS, nperseg=40000)
            db = 10 * np.log10(np.maximum(p, np.finfo(float).tiny))
            if kind == "battery_high":
                axes[1, 0].plot(f / 1000, db, color=teal if k else gray,
                                alpha=.85, lw=.75, label="去梳" if k else "原始")
            zoom = (f >= 42120) & (f <= 42340)
            axes[1, 1].plot(f[zoom] / 1000, db[zoom], color=color, lw=1.45,
                            ls="--" if k else "-", marker="." if k else None,
                            label=f"{label} {'去梳' if k else '原始'} {band[kind][k]:.2f} µV")
    axes[1, 0].set(title="C. 高平台全频 Welch PSD", xlabel="频率 (kHz)",
                   ylabel="PSD (dB re 1 V²/Hz)", xlim=(0, 200))
    axes[1, 0].legend(frameon=False, loc="upper right")
    axes[1, 1].axvspan(42.20, 42.26, color="#CDD7D7", alpha=.45, zorder=0)
    axes[1, 1].set(title="D. 42.23 kHz 局部：图例为阴影频带 RMS", xlabel="频率 (kHz)",
                   ylabel="PSD (dB re 1 V²/Hz)")
    axes[1, 1].legend(frameon=False, loc="upper left", fontsize=8)
    fig.savefig(OUT / "battery_ch06_comb_before_after.png", dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    if sys.argv[1:] == ["--refine-boundaries"]:
        OUT.mkdir(parents=True, exist_ok=True)
        refine_sjq_boundaries()
    elif sys.argv[1:] == ["--plot"]:
        plot_results()
    elif sys.argv[1:] == ["--plot-battery"]:
        plot_battery_example()
    elif not sys.argv[1:]:
        main()
    else:
        raise SystemExit("Expected no arguments, --refine-boundaries, --plot or --plot-battery")
