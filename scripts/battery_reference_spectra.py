"""Raw synchronized Welch cross spectra against CH8; no waveform cancellation."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft, signal

from battery_20261120_extract import FS, OUT
from battery_20261120_stack import DEST as STACK
from battery_20261120_test import sections
from battery_comb_report import timing

DEST = OUT / "reference_search"
SIZE = FS // 10
F = fft.rfftfreq(SIZE, 1 / FS)
REGIONS = ("bg", "active", "down", "up")
BANDS = ((40, 60), (42200, 42260))


def cross_coherence(p, c):
    return np.clip(abs(c) ** 2 / np.maximum(p * p[7:8], 1e-300), 0, 1)


def extract(row, checks, edges, cycles, raw_root=None):
    tag = row["tag"]
    target = DEST / "spectral_cache" / f"{tag}.npz"
    if target.exists():
        return
    q = checks[tag]
    if not all(v["integrity_ok"] and v["time_compatible"] for v in q):
        raise ValueError(f"Preflight failed: {tag}")
    specs, _, _ = timing(row, edges, cycles)
    sums = np.zeros((4, 12, len(F)))
    crosses = np.zeros_like(sums, dtype=complex)
    counts = np.zeros(4, dtype=int)
    times, bandpowers = [], []
    local = []
    hann = signal.windows.hann(SIZE, sym=False)
    norm = np.ones(len(F)) * (2 / (FS * np.dot(hann, hann)))
    norm[[0, -1]] /= 2
    blocks_seen = 0
    epoch_p = np.zeros((12, len(F)))
    epoch_c = np.zeros_like(epoch_p, dtype=complex)
    epoch_states = []
    epoch_start = 0
    path = Path(row["source"])
    if raw_root is not None:
        path = raw_root / path.relative_to(Path("D:/Lab/raw/TC2-电池电源标定"))
    with TdmsFile.open(path) as td:
        group, = td.groups()
        channels = group.channels()
        if len(channels) != 12 or any(len(c) != v["samples"] or
                not np.isclose(c.properties["wf_increment"] * FS, 1, rtol=1e-9, atol=0)
                for c, v in zip(channels, q)):
            raise ValueError(f"Changed source: {tag}")
        with np.load(OUT/"ch8_rms_stack"/"moments_1ms"/f"{tag}.npz") as prior:
            for i, ch in enumerate(channels):
                samples = ch[:SIZE].reshape(100, FS//1000)
                np.testing.assert_allclose(samples.mean(1), prior["mean_v"][:100,i], rtol=1e-9, atol=1e-12)
                np.testing.assert_allclose(samples.var(1), prior["variance_v2"][:100,i], rtol=1e-8, atol=1e-14)
        carry = np.empty((12, 0))
        for chunk in td.data_chunks():
            a = np.concatenate((carry, np.stack([c[:] for c in chunk[group.name].channels()])), axis=1)
            n = a.shape[1] // SIZE
            carry = a[:, n * SIZE:].copy()
            # Bound FFT temporaries even when the acquisition wrote a large TDMS chunk.
            for start in range(0, n, 20):
                stop = min(start + 20, n)
                x = a[:, start * SIZE:stop * SIZE].reshape(12, stop-start, SIZE)
                z = fft.rfft((x-x.mean(-1, keepdims=True))*hann, axis=-1, workers=2)
                p = abs(z) ** 2 * norm
                c = z * z[7:8].conj() * norm
                t = (np.arange(blocks_seen, blocks_seen + stop-start) + .5) / 10
                masks = np.zeros((4, len(t)), dtype=bool)
                for state, lo, hi in sections(row["group"], row["duration_s"]):
                    masks[0 if state == "bg" else 1] |= (t-.05 >= lo-1e-9) & (t+.05 <= hi+1e-9)
                for lo, hi, state in specs:
                    if state != "background":
                        masks[2 if state == "down_plateau" else 3] |= (t-.05 >= lo-1e-9) & (t+.05 <= hi+1e-9)
                for k, mask in enumerate(masks):
                    sums[k] += p[:, mask].sum(1)
                    crosses[k] += c[:, mask].sum(1)
                    counts[k] += mask.sum()
                times.extend(t)
                bandpowers.append(np.stack([p[:, :, (F>=lo)&(F<=hi)].sum(-1).T * 10 for lo,hi in BANDS], axis=-1))
                for k in range(len(t)):
                    epoch_p += p[:, k]
                    epoch_c += c[:, k]
                    epoch_states.append(0 if masks[0,k] else 1 if masks[1,k] else -1)
                    if len(epoch_states) == 100:
                        state = epoch_states[0] if len(set(epoch_states)) == 1 else -1
                        if state >= 0:
                            pp, cc = epoch_p/100, epoch_c/100
                            coh = cross_coherence(pp, cc)
                            for label,lo,hi in [("50Hz",40,60),("42k",42200,42260),("full",10,200000)]:
                                ix = (F>=lo)&(F<=hi)
                                # Explained-power ratio, not coherence at a hand-picked maximum.
                                weighted = (coh[:,ix]*pp[:,ix]).sum(1)/np.maximum(pp[:,ix].sum(1),1e-300)
                                for ch in range(12):
                                    local.append(dict(tag=tag,state=REGIONS[state],start_s=epoch_start,
                                                      ch=ch+1,band=label,coherence=weighted[ch],
                                                      rms_uv=np.sqrt(pp[ch,ix].sum()*10)*1e6))
                        epoch_start = (blocks_seen+k+1)/10
                        epoch_p.fill(0); epoch_c.fill(0); epoch_states=[]
                blocks_seen += stop-start
    if blocks_seen != q[0]["samples"] // SIZE:
        raise ValueError(f"Incomplete stream: {tag}")
    denom = np.maximum(counts[:,None,None], 1)
    np.savez_compressed(target, f=F, psd=sums/denom, csd=crosses/denom, counts=counts,
                        t=times, bandpower=np.concatenate(bandpowers), source=str(path), source_bytes=path.stat().st_size)
    pd.DataFrame(local).to_csv(DEST/"spectral_cache"/f"{tag}_epochs.csv",index=False,encoding="utf-8-sig")
    print(f"{tag}: raw cross spectra complete, blocks={blocks_seen}", flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag")
    parser.add_argument("--raw-root",type=Path)
    args=parser.parse_args()
    (DEST/"spectral_cache").mkdir(parents=True,exist_ok=True)
    inventory=json.loads((OUT/"inventory.json").read_text("utf-8"))
    checks={r["tag"]:r["qc"] for r in json.loads((OUT/"ch8_rms_stack"/"preflight.json").read_text("utf-8"))}
    edges=pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    cycles=pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    for row in inventory:
        if args.tag is None or args.tag == row["tag"]:
            extract(row,checks,edges,cycles,args.raw_root)


if __name__ == "__main__":
    main()
