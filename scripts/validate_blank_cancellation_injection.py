"""Paired software injection on measured backgrounds, with separate calibration angles."""
import argparse
from collections import defaultdict
from pathlib import Path
import re

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.fft import rfft
from scipy.signal import oaconvolve, windows

from explore_blank_cancellation import EDGE, FS, LAB, SIZE, load_v2, phase, train

CHANNELS = (5, 6)
CALIBRATION = {0, 90, 180, 270}
DT = .1
N = round(FS * DT)
FPR = .05
METHODS = ("raw", "frozen_phase_blank")
BAND = (42200, 42260)
GRIDS = {
    "tone_42230": (0, 1, 2, 3, 4, 5, 7.5, 10, 15, 20, 30, 50),
    "third_harmonic": (0, 5, 10, 20, 40, 80, 120, 160, 250, 400, 800, 1600, 3200, 6400),
    "biphasic_pulse": (0, 10, 20, 40, 80, 120, 160, 250, 400, 600, 1000, 1600, 2500, 4000, 6400),
}
TONE = np.arange(N) * (2 * np.pi * 42230 / FS)
HANN = windows.hann(N, sym=False)
TARGET = (np.fft.rfftfreq(N, 1/FS) >= BAND[0]) & (np.fft.rfftfreq(N, 1/FS) <= BAND[1])
STEP = np.arange(-20, 21)
PULSE = np.exp(-.5*((STEP + 6)/3)**2) - np.exp(-.5*((STEP - 6)/3)**2)
PULSE /= abs(PULSE).max()
KERNEL = PULSE[::-1] / np.dot(PULSE, PULSE)
PULSE_RESPONSE = np.convolve(PULSE, KERNEL)
HALF = len(PULSE)-1
AMPLITUDE_UNIT = {"tone_42230":"uV_rms", "third_harmonic":"uV_rms", "biphasic_pulse":"uV_peak"}
FLOOR = np.finfo(float).tiny


def get_blank_pairs():
    root = next((LAB / "水塔实验" / "海试样件_电池标定").glob("2026-11-30*")) / "阵列"
    tc = next(root.glob("TC2*"))
    angle_groups = defaultdict(list)
    for f in tc.rglob("*.tdms"):
        if f.parent.name != "空白背景" or not any(p.startswith("1.6m") for p in f.parts):
            continue
        angle = int(re.search(r"β-(\d+)", f.parent.parent.name)[1])
        angle_groups[angle].append(f)
    assert sorted(angle_groups) == list(range(0, 360, 45))
    assert all(len(group)==2 for group in angle_groups.values())
    for angle, pair in sorted(angle_groups.items()):
        a,b = sorted(pair)
        yield angle, a, b
        yield angle, b, a


def read(path, start, size):
    with TdmsFile.open(path) as td:
        cs = td.groups()[0].channels()
        start_i = round(start * FS)
        if td.file_status.incomplete_final_segment or any(
                not np.isclose(cs[c-1].properties["wf_increment"] * FS, 1) for c in CHANNELS):
            raise ValueError(f"Incompatible TDMS: {path}")
        x = np.stack([cs[c-1][start_i:start_i+size] for c in CHANNELS], dtype=float)
        if x.shape != (len(CHANNELS), size) or not np.isfinite(x).all():
            raise ValueError(f"Insufficient usable input: {path}")
    return x - x.mean(axis=1, keepdims=True)


def estimate(v2, params, x, f0, tpl):
    freq, phi = phase(v2, params, x, f0)
    if phi is None:
        raise ValueError(f"Phase anchor lost: {freq} vs {f0}")
    model = tpl((phi/(2*np.pi)-tpl.x[0]) % 1 + tpl.x[0])
    return x-model, phi, freq


def band_fft(x):
    return rfft(x * HANN, axis=-1)[..., TARGET] * np.sqrt(2 / (N * np.dot(HANN, HANN)))


def harmonics(x, phi):
    return 2 * np.sum(x * HANN * np.exp(-3j*phi), axis=-1) / HANN.sum() / np.sqrt(2)


def pulse_scan(y, centers, grid):
    r = oaconvolve(y, KERNEL[None, :], mode="same", axes=-1)
    r = r[:, HALF:-HALF]
    pos = centers-HALF
    ids = pos[:, None] + np.arange(-HALF, HALF+1)
    baseline_local = r[np.arange(len(r))[:, None], ids]
    outside = np.array([max(np.max(abs(a[:i-HALF]), initial=0),
                            np.max(abs(a[i+HALF+1:]), initial=0)) for a,i in zip(r,pos)])
    return np.stack([np.maximum(outside, abs(baseline_local+u*PULSE_RESPONSE).max(1)) for u in grid],axis=1)


def scan(x_uv, phi, offsets, centers):
    tone_uv = np.sqrt(2) * np.sin(TONE[None,:] + offsets[:,None])
    harmonic_uv = np.sqrt(2) * np.sin(3*phi + offsets[:,None])
    b = band_fft(x_uv)
    s = band_fft(tone_uv)
    g = np.asarray(GRIDS["tone_42230"])
    yield "tone_42230", np.linalg.norm(b[:,None,:]+g[None,:,None]*s[:,None,:], axis=-1)
    b = harmonics(x_uv, phi)
    s = harmonics(harmonic_uv, phi)
    yield "third_harmonic", abs(b[:,None]+np.asarray(GRIDS["third_harmonic"])[None,:]*s[:,None])
    yield "biphasic_pulse", pulse_scan(x_uv, centers, GRIDS["biphasic_pulse"])


def level_score(kind, y, phi):
    if kind == "tone_42230":
        return float(np.linalg.norm(band_fft(y)))
    if kind == "third_harmonic":
        return float(abs(harmonics(y, phi)))
    return float(abs(oaconvolve(y, KERNEL, mode="same")[HALF:-HALF]).max())


def sentinel(v2, params, x, f0, tpl, name, angle, channel):
    base, phi, _ = estimate(v2, params, x, f0, tpl)
    win = slice(FS//2, FS//2+N)
    pulse = np.zeros(N)
    pos = N//2
    pulse[pos-20:pos+21] = 1000 * PULSE
    cases = (("tone_42230", (7.5, 10), np.sqrt(2)*np.sin(TONE+.7)),
             ("third_harmonic", (20, 160), np.sqrt(2)*np.sin(3*phi[win]+.7)),
             ("biphasic_pulse", (1000,), pulse/1000))
    for family, amp, u in ((family, amp, shape*amp) for family, levels, shape in cases for amp in levels):
        injected = x.copy()
        injected[win] += u*1e-6
        full, new_phi, freq = estimate(v2, params, injected-injected.mean(), f0, tpl)
        observed = (full-base)[win] * 1e6
        residual = observed-u
        extra = residual.std()
        yield dict(file=name, angle=angle, channel=channel, type=family, input_amplitude_uv=amp,
                   input_unit=AMPLITUDE_UNIT[family], fundamental_hz=freq,
                   retention_projection=np.dot(observed, u)/np.dot(u,u), extra_rms_uv=extra,
                   relative_error=np.linalg.norm(residual)/np.linalg.norm(u),
                   blank_score_uv=level_score(family, base[win]*1e6, phi[win]),
                   fixed_phase_score_uv=level_score(family, base[win]*1e6+u, phi[win]),
                   realigned_score_uv=level_score(family, full[win]*1e6, new_phi[win]))


def sentinel_rows():
    v2 = load_v2()
    params = v2.Params()
    done = set()
    for angle,path,reference in get_blank_pairs():
        if angle in CALIBRATION or angle in done:
            continue
        done.add(angle)
        j = CHANNELS.index(6)
        ((f0,tpl),) = train(v2,params,read(reference,.8,SIZE)[j:j+1])
        yield from sentinel(v2,params,read(path,5.,SIZE)[j],f0,tpl,path.name,angle,6)


def score_rows():
    rng = np.random.default_rng(20261202)
    v2 = load_v2()
    params = v2.Params()
    q_s = 10.
    read_s = 2.
    count = round(q_s / DT)
    for angle, path, reference in get_blank_pairs():
        bg = read(reference, .8, SIZE)
        with_context = read(path, read_s, round(q_s*FS) + 2*EDGE)
        calib = angle in CALIBRATION
        result, parts = [], []
        for j, (channel, (f0,tpl)) in enumerate(zip(CHANNELS, train(v2,params,bg))):
            if tpl is None:
                raise ValueError(f"Blank reference phase missing: {reference.name}/{channel}")
            dc = with_context[j]
            clean, phi, freq = estimate(v2,params,dc,f0,tpl)
            indexes = slice(EDGE,-EDGE)
            phiw = phi[indexes].reshape(count,N)
            offsets = rng.uniform(0,2*np.pi,count)
            centers = rng.integers(N//10,9*N//10,count)
            for method, y in zip(METHODS, (dc,clean)):
                y = y[indexes].reshape(count,N) * 1e6
                for family, values in scan(y,phiw,offsets,centers):
                    for col, amp in enumerate(GRIDS[family]):
                        for k, value in enumerate(values[:,col]):
                            result.append(dict(file=path.name, reference=reference.name, angle=angle,
                                split="calibration" if calib else "heldout", channel=channel, method=method, type=family,
                                nominal_start_s=round(read_s+.1+k*DT,6), amplitude_uv=amp,
                                unit=AMPLITUDE_UNIT[family], score_uv=value))
            parts.append(dict(file=path.name, reference=reference.name, angle=angle,
                              split="calibration" if calib else "heldout", channel=channel,
                              anchor_hz=f0, measured_hz=freq, blank_rms_uv=dc[indexes].std()*1e6,
                              residual_rms_uv=clean[indexes].std()*1e6, scoring_windows=count,
                              background_path=str(path),reference_path=str(reference)))
        print(angle,path.name,"score rows",len(result),flush=True)
        yield result, parts


def summarize(scores):
    tables, by_file = [], []
    for (c,m,t), group in scores.groupby(["channel","method","type"]):
        cal = group.query("split=='calibration' and amplitude_uv==0")["score_uv"]
        hold = group.query("split=='heldout'")
        negative = hold.query("amplitude_uv==0")["score_uv"]
        for scheme, threshold in (("frozen_calibration",cal.quantile(1-FPR,interpolation="higher")),
                                  ("matched_heldout_5pct_diagnostic",negative.quantile(1-FPR,interpolation="higher"))):
            for a,g in hold.groupby("amplitude_uv"):
                y = g.assign(hit=g.score_uv>threshold)
                files = y.groupby(["angle","file"]).hit.agg(["sum","count"]).reset_index()
                fraction = files["sum"]/files["count"]
                meta = dict(channel=c,method=m,type=t,threshold_scheme=scheme,threshold_uv=threshold,
                            injected_uv=a,unit=AMPLITUDE_UNIT[t])
                tables.append(dict(**meta,n_files=len(files),n_windows=len(y),hits=int(y.hit.sum()),
                                   rate=float(y.hit.mean()),min_file_rate=fraction.min(),max_file_rate=fraction.max(),
                                   calibration_blank_rate=float((cal>threshold).mean()),
                                   heldout_blank_rate=float((negative>threshold).mean())))
                by_file.extend(dict(**meta, angle=r["angle"],file=r["file"], hits=r["sum"],n_windows=r["count"])
                               for r in files.to_dict("records"))
    return pd.DataFrame(tables), pd.DataFrame(by_file)


def plot(summary,out):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    fig, axes = plt.subplots(2,3,figsize=(13,6), layout="constrained")
    for i,c in enumerate(CHANNELS):
        for j,(kind,title) in enumerate(zip(GRIDS,("42.23 kHz band","Third harmonic","Biphasic pulse"))):
            ax = axes[i,j]
            z = summary[(summary.channel==c)&(summary.type==kind)&
                        (summary.threshold_scheme=="matched_heldout_5pct_diagnostic")&(summary.injected_uv>0)]
            for method, color, label in zip(METHODS,("#58677d","#a23b36"),("Raw","Frozen blank template")):
                g=z[z.method==method]
                ax.semilogx(g.injected_uv,g.rate,marker="o",ms=3,color=color,label=label)
            ax.axhline(.8,linestyle=":",color="#777")
            ax.set(title=f"CH{c} | {title}", ylim=(0,1.025), ylabel="Detection rate" if j==0 else None,
                   xlabel=("Injected voltage (uV peak)" if j==2 else "Injected voltage (uV RMS)"))
            ax.grid(axis="y",alpha=.22)
    axes[0,0].legend(frameon=False,fontsize=8,loc="lower right")
    fig.suptitle("Digital injection on held-out measured backgrounds | diagnostic at matching ~5% window FPR")
    fig.savefig(out/"matched_false_alarm_curves.png",dpi=165)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--sentinel-only", action="store_true", help="Write only the realignment-check CSV to --output.")
    args = p.parse_args()
    out = args.output
    if args.sentinel_only:
        assert not out.exists()
        pd.DataFrame(sentinel_rows()).to_csv(out,index=False)
        return
    out.mkdir(parents=True,exist_ok=False)
    a,b = [],[]
    for rows, parts in score_rows():
        a.extend(rows)
        b.extend(parts)
    c = list(sentinel_rows())
    scores = pd.DataFrame(a)
    assert np.isfinite(scores.score_uv).all() and len(b)==32 and len(c)==20
    summary, by_file = summarize(scores)
    scores.to_csv(out/"window_scores.csv.gz",index=False,compression="gzip")
    pd.DataFrame(b).to_csv(out/"manifest_and_blank_rms.csv",index=False)
    pd.DataFrame(c).to_csv(out/"injection_realign_scores.csv",index=False)
    summary.to_csv(out/"detection_curves.csv",index=False)
    by_file.to_csv(out/"detection_by_background_file.csv",index=False)
    plot(summary,out)


if __name__ == "__main__":
    main()
