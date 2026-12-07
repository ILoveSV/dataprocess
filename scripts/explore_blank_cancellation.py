"""Compare a frozen phase template with direct blank-waveform subtraction."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.interpolate import CubicSpline
from scipy.signal import welch

from audit_comb_retention_and_boundaries import FS, load_v2

ROOT = Path(__file__).resolve().parents[1]
LAB = Path("D:/Lab/raw")
CHANNELS = (1, 2, 3, 4, 5, 6, 7, 9, 10)
METHODS = ("raw", "pointwise_blank", "frozen_phase_blank")
SIZE = round(1.2 * FS)
EDGE = FS // 10
HANN_SIZE = FS // 10
KNOWN = (42200, 42260)
SCAN = np.arange(1000, 199751, 250)
BANDS = ((1000, 20000), (20000, 41900), (42550, 80000), (80000, 200000))
FFT_HZ = np.fft.rfftfreq(HANN_SIZE, 1 / FS)
SCAN_IND = np.searchsorted(FFT_HZ, SCAN)
SPECIAL_MASKS = [(FFT_HZ >= KNOWN[0]) & (FFT_HZ <= KNOWN[1])]
SPECIAL_MASKS += [(FFT_HZ >= lo) & (FFT_HZ < hi) for lo, hi in BANDS]
SPECIAL_NAMES = ["42200-42260", *(f"{lo}-{hi}" for lo, hi in BANDS)]
SCAN_NAMES = [f"{lo}-{hi}" for lo, hi in zip(SCAN[:-1], SCAN[1:])]


def clip(td, sec):
    group, = td.groups()
    cs = group.channels()
    start = round(sec * FS)
    if td.file_status.incomplete_final_segment or any(
            not np.isclose(cs[c - 1].properties["wf_increment"] * FS, 1) for c in CHANNELS):
        raise ValueError("TDMS integrity/time axis not compatible")
    x = np.stack([cs[c - 1][start:start + SIZE] for c in CHANNELS], dtype=float)
    if x.shape != (len(CHANNELS), SIZE) or not np.isfinite(x).all():
        raise ValueError(f"Invalid clip at {sec}")
    return x - x.mean(axis=1, keepdims=True)


def phase(v2, params, x, anchor=None):
    f0, *_ = v2.estimate_f0(x, FS, params)
    if not np.isfinite(f0) or (anchor is not None and abs(f0 - anchor) > .015 * anchor):
        return f0, None
    # The alignment follows only the ordinary channel's own fundamental.
    return f0, v2.seg_phase(x, f0, FS, [0, len(x)], params.demod_bw_hz)


def train(v2, params, blank):
    templates = []
    count = 256
    nodes = (np.arange(count) + .5) / count
    for x in blank:
        f0, phi = phase(v2, params, x)
        if phi is None:
            templates.append((f0, None))
            continue
        cell = np.floor(phi[EDGE:-EDGE] / (2 * np.pi) % 1 * count).astype(int)
        n = np.bincount(cell, minlength=count)
        if (n == 0).any():
            templates.append((f0, None))
            continue
        levels = np.bincount(cell, weights=x[EDGE:-EDGE], minlength=count) / n
        levels -= levels.mean()
        templates.append((f0, CubicSpline(np.r_[nodes, nodes[0]+1], np.r_[levels, levels[0]], bc_type="periodic")))
    return templates


def views(v2, params, x, blank, templates):
    cleaned = np.full_like(x, np.nan)
    anchors = []
    for i, (row, (fref, template)) in enumerate(zip(x, templates)):
        f0, phi = phase(v2, params, row, fref) if template is not None else (np.nan, None)
        anchors.append(f0)
        if phi is not None:
            cleaned[i] = row - template((phi/(2*np.pi) - template.x[0]) % 1 + template.x[0])
    return np.stack((x, x-blank, cleaned))[:, :, EDGE:-EDGE], anchors


def analyze_clip(v2, params, dataset, name, role, repeat, stage, sec, td, ref):
    ref_file, ref_s, blank, templates = ref
    y, f0 = views(v2, params, clip(td, sec), blank, templates)
    _, p = welch(y, FS, nperseg=HANN_SIZE, window="hann", axis=-1)
    spec = np.stack([10 * p[..., keep].sum(-1) for keep in SPECIAL_MASKS], axis=-1)
    scan = 10 * np.add.reduceat(p, SCAN_IND, axis=-1)[..., :-1]
    bands = np.concatenate((spec, scan), axis=-1)
    std = np.std(y, axis=-1)
    rows = [dict(dataset=dataset, file=name, role=role, repeat=repeat, stage=stage,
                 clip_input_start_s=sec, scored_start_s=sec+.1, scored_end_s=sec+1.1,
                 reference_file=ref_file, reference_input_start_s=ref_s,
                 method=m, channel=c, fundamental_hz=f0[j], std_uv=std[i,j]*1e6,
                 rms_42230_uv=np.sqrt(spec[i,j,0])*1e6)
            for i,m in enumerate(METHODS) for j,c in enumerate(CHANNELS)]
    return rows, bands


def batches():
    bare = LAB / "水塔实验" / "海试样件_电池标定"
    paths = {p.name[:14]:p for p in (bare/"2026-11-20_正面侧面").rglob("*.tdms")}
    cycles = pd.read_csv(ROOT/"analysis/battery_20261120/ch8_triggered_stack/cycles.csv", dtype={"tag":str})
    blanks = {tag:paths["20261120"+tag] for tag in ("150341", "150823")}
    battery = []
    for (tag, state), group in cycles.groupby(["tag", "state"]):
        is_blank = state == "bg"
        role = "independent_blank" if tag in blanks else ("mixed_file_blank" if is_blank else "signal")
        if role == "mixed_file_blank":
            continue
        for i,r in enumerate(group.itertuples()):
            a,b = round(r.start_s+1, 2), round(r.mid_s+1, 2)
            if r.starting_polarity != -1:
                a,b = b,a
            ref = blanks["150823" if tag == "150341" else "150341"]
            battery.append((paths["20261120"+tag], role, i+1, {"low":b,"high":a}, ref, .8))
    assert len({p for p,r,*_ in battery if r=="signal"}) == 11
    yield "battery_1120_TC2", battery

    root = bare/"2026-11-25_角度距离对照"/"阵列"/"TC1"/"左前方"/"4m"/"β0-未密封"
    bg, = (root/"背景").glob("*.tdms")
    far = [(p, "signal", 1, {"pre":1.6,"high":5.8,"post":10.6}, bg, .2)
           for p in sorted((root/"8v").glob("*.tdms"))]
    assert len(far) == 5
    far.append((bg, "held_blank_intervals_same_file", 1, {"pre":1.6,"high":5.8,"post":10.6}, bg, .2))
    yield "sea_1125_TC1_8V_4m", far


def difference(powers, dataset):
    high = powers["high"]
    if dataset.startswith("battery"):
        baseline = powers["low"]
    else:
        # A rise must exceed both OFF windows, and a fall must be below both.
        baseline = np.clip(high, np.minimum(powers["pre"], powers["post"]),
                           np.maximum(powers["pre"], powers["post"]))
    # Signed contrasts; never take sqrt(test power minus blank power).
    return 10 * np.log10(np.maximum(powers["high"], 1e-30)/np.maximum(baseline, 1e-30))


def scan_hits(delta, names, dataset):
    hits = []
    for direction in (1, -1):
        for m in METHODS:
            if m=="pointwise_blank":
                continue
            pos = delta[delta.role.eq("signal") & delta.method.eq(m)]
            neg = delta[~delta.role.eq("signal") & delta.method.eq(m)]
            for c in CHANNELS:
                terms = [pos[pos.channel.eq(c)].sort_values("file"), neg[neg.channel.eq(c)]]
                signal, control = [d[names].to_numpy()*direction for d in terms]
                # Repeat files, not windows, count as the units of evidence.
                signal_ok = np.isfinite(signal).all(axis=0)
                control_ok = np.isfinite(control).all(axis=0)
                limits = np.maximum(.5, np.max(np.abs(control), axis=0) + .25)
                found = (signal > limits)
                dev, verify = found[::2], found[1::2]
                keep = signal_ok & control_ok & (dev.sum(0)>=np.ceil(.8*len(dev))) & (
                    verify.sum(0)>=np.ceil(.8*len(verify)))
                for j in np.flatnonzero(keep):
                    band = names[j]
                    lo, hi = map(int, band.split("-"))
                    if lo < 42550 and hi > 41900:
                        continue
                    raw = delta[delta.role.eq("signal") & delta.method.eq("raw") & delta.channel.eq(c)]
                    hits.append(dict(dataset=dataset, method=m, channel=c, band=band,
                                     direction="rise" if direction==1 else "fall", median_db=np.median(signal[:,j])*direction,
                                     control_abs_max_db=limits[j]-.25 if limits[j]>.5 else np.max(abs(control[:,j])),
                                     threshold_db=limits[j], dev_hits=int(dev[:,j].sum()), dev_n=len(dev),
                                     check_hits=int(verify[:,j].sum()), check_n=len(verify),
                                     raw_median_db=float(raw[band].median())))
    return hits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset", choices=("battery_1120_TC2", "sea_1125_TC1_8V_4m"))
    args = parser.parse_args()
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    v2 = load_v2()
    params = v2.Params()
    meta, contrasts, hits = [], [], []
    for dataset, trials in batches():
        if args.dataset and dataset != args.dataset:
            continue
        refs = {}
        for path, role, repeat, stages, ref, ref_s in trials:
            if ref not in refs:
                with TdmsFile.open(ref) as td:
                    bg = clip(td, ref_s)
                refs[ref] = (ref.name, ref_s, bg, train(v2, params, bg))
            power = {}
            with TdmsFile.open(path) as td:
                for stage, sec in stages.items():
                    rows, power[stage] = analyze_clip(v2, params, dataset, path.name, role, repeat, stage, sec, td, refs[ref])
                    meta.extend(rows)
            d = difference(power, dataset)
            for i,m in enumerate(METHODS):
                for j,c in enumerate(CHANNELS):
                    contrasts.append(dict(dataset=dataset, file=path.name, role=role, repeat=repeat, method=m, channel=c,
                                          **dict(zip(SPECIAL_NAMES+SCAN_NAMES, d[i,j]))))
        print(dataset, len(trials), "comparisons", flush=True)
    d = pd.DataFrame(contrasts)
    keys = ["dataset","file","role","method","channel"]
    files = d.groupby(keys, as_index=False).median(numeric_only=True).drop(columns=["repeat"])
    for dataset, group in files.groupby("dataset"):
        hits.extend(scan_hits(group, SCAN_NAMES, dataset))
    pd.DataFrame(meta).to_csv(out/"clip_metrics.csv", index=False)
    d.to_csv(out/"paired_clip_contrasts_db.csv", index=False)
    files.to_csv(out/"file_contrasts_db.csv", index=False)
    pd.DataFrame(hits, columns=["dataset","method","channel","band","direction","median_db","control_abs_max_db",
                               "threshold_db","dev_hits","dev_n","check_hits","check_n","raw_median_db"]).to_csv(
                                   out/"screen_passes.csv", index=False)
    print(pd.DataFrame(hits).to_string(index=False))


if __name__ == "__main__":
    main()
