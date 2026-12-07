"""Run raw preflight and cache full-rate 100 ms windows for the angle campaign."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd

from lab_raw_paths import SEA_RAW
from shape_preprocess import read_tdms

ROOT = SEA_RAW/"2026-11-30_全角度扫描"/"阵列"
OUT = Path(__file__).resolve().parents[1]/"analysis"/"sea_angle_20261130"


def extract(p):
    rel = p.relative_to(ROOT)
    device = "TC1" if rel.parts[0].startswith("TC1") else "TC2"
    distance = 3. if any(s.startswith("3m") for s in rel.parts) else 1.6
    angles = re.findall(r"β-?(\d+)", str(rel.parent))
    beta = int(angles[0]) if angles else None
    blank = "背景" in p.parent.name
    tag = p.stem
    item = dict(tag=tag,path=str(p),device=device,distance=distance,beta=beta,blank=blank)
    cache = OUT/"cache"/(tag+".npz")
    try:
        if not cache.exists():
            d = read_tdms(p)
            assert len(d.channels)==12
            expected = "1855C19" if device=="TC1" else "1B5105D"
            assert all(expected in c.upper() for c in d.channels), d.channels
            np.savez_compressed(cache,dc=d.mean_mv,rms=d.rms_mv,
                                qc=json.dumps(d.qc),duration=d.duration_s)
        with np.load(cache) as z:
            item.update(duration=float(z["duration"]), qc=str(z["qc"]),error="")
    except Exception as exc:
        item["error"] = repr(exc)
    return item


def main():
    (OUT/"cache").mkdir(exist_ok=True,parents=True)
    files=sorted(ROOT.rglob("20261130*.tdms"))
    assert len(files)==126 and len({p.stem for p in files})==126
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows=[]
        for i,row in enumerate(pool.map(extract,files),1):
            rows.append(row)
            if i%10==0 or row["error"]:
                print(i,row["tag"],row["error"],flush=True)
    pd.DataFrame(rows).to_csv(OUT/"inventory_qc.csv",index=False,encoding="utf-8-sig")


if __name__=="__main__":
    main()
