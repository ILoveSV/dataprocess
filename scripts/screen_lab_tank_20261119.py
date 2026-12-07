"""Per-record causal features for the laboratory tank controls and HV trials."""
from pathlib import Path
import hashlib
import numpy as np
import pandas as pd
from analyze_202611_tank_e import array_features, pulse_metrics

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "analysis/lab_background_screen_20261119"
RAW = Path("D:/Lab/raw/水下信号探测")
PRE = BASE / "experiments/202611_tank_e/array_records.csv"


def third(x):
    return np.partition(x, -3, axis=-1)[..., -3]


def haar(x, step):
    n = len(x) // (2*step)
    m = x[:n*2*step].reshape(n, 2, step, -1).mean(axis=2)
    return abs(m[:, 1] - m[:, 0])


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    inv = pd.read_csv(PRE)
    files = sorted(RAW.rglob("*.tdms"))
    assert {p.relative_to(RAW).as_posix() for p in files} == set(inv.path)
    assert all((RAW / r.path).stat().st_size == r.bytes for r in inv.itertuples())
    for _, g in inv[inv.filename.duplicated(keep=False)].groupby("filename"):
        hashes = []
        for p in g.path:
            with (RAW/p).open("rb") as f:
                hashes.append(hashlib.file_digest(f, "sha256").hexdigest())
        assert len(set(hashes)) == 1
    rows, records = [], []
    for i, r in enumerate(inv.drop_duplicates("filename").itertuples(), 1):
        dv, rms, mean, peak, n, stamp, ni = array_features(RAW/r.path)
        assert n == r.samples and ni == r.ni_first and stamp == r.wf_start_time
        audit, _ = pulse_metrics(dv, rms, mean, peak)
        assert np.isclose(audit["pulse_score"], r.pulse_score) and audit["clusters"] == r.clusters
        good = np.array([int(s)-1 for s in audit["channels"].split(";")])
        mean, dv, rms, peak = [v[:, good] for v in (mean, dv, rms, peak)]
        ref = np.median(rms[:1000],axis=0)
        bias = np.median(mean[:1000],axis=0)
        score = third(dv / np.maximum(np.quantile(dv[:1000],.99,axis=0),1e-12))
        hscale = {s:np.maximum(np.quantile(haar(mean[:1000],s),.95,axis=0),1e-12) for s in (1,10,50)}
        condition = ("salt_high" if any(x in r.group.lower() for x in ("/15kv","/16kv"))
                     else "salt_low" if "盐" in r.group else "fresh" if "信号源" in r.group
                     else "empty" if "空桶" in r.group else "blank")
        key = dict(file=r.filename, date=r.filename[:8], detector="TC1" if "1855C19" in ni else "TC2",
                   condition=condition, group=r.group)
        rr = []
        for j in range(len(mean)//1000):
            k = slice(j*1000,(j+1)*1000)
            loc = mean[k]
            shift = 1e6*(np.median(loc,axis=0)-bias)
            rj = dict(**key, second=j, rms_db=np.median(20*np.log10(np.median(rms[k],axis=0)/ref)),
                      dc_uv=np.median(shift), abs_channel_dc_uv=np.median(abs(shift)),
                      peak_mv=1000*peak[k].max(), diff3=score[k].max())
            for s, norm in hscale.items():
                rj[f"haar{s}_3"] = third(haar(loc,s)/norm).max()
            rr.append(rj)
        rows.extend(rr)
        seg = pd.DataFrame(rr[1:])
        records.append(dict(**key, seconds=n/400000, healthy=len(good), baseline_mv=np.median(ref)*1000,
                            end_rms_db=rr[-1]["rms_db"], end_dc_uv=rr[-1]["dc_uv"],
                            end_abs_channel_dc_uv=rr[-1]["abs_channel_dc_uv"],
                            diff3=audit["pulse_score"], clusters=audit["clusters"],
                            **{f"max_{c}":seg[c].max() for c in ("peak_mv","haar1_3","haar10_3","haar50_3")}))
        if i%10==0:
            print("Tank", i, flush=True)
    pd.DataFrame(records).to_csv(OUT/"tank_files.csv",index=False)
    pd.DataFrame(rows).to_csv(OUT/"tank_seconds.csv",index=False)


if __name__ == "__main__":
    run()
