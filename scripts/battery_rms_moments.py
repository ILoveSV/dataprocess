"""Read-only 1 ms voltage moments and TDMS preflight for the battery recordings."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np
from nptdms import TdmsFile

from battery_20261120_extract import OUT, FS
from shape_preprocess import WindowStats
from tdms_preflight import scan

DEST = OUT/"ch8_rms_stack"
MOMENTS = DEST/"moments_1ms"
BIN = FS//1000


def read_moments(path):
    with TdmsFile.open(path) as f:
        group, = f.groups()
        channels = group.channels()
        expected = [f"cDAQ9188-1B5105DMod{m}/ai{i}" for m in (1,2,3) for i in range(4)]
        if [c.properties.get("NI_ChannelName") for c in channels]!=expected or any(
            not np.isclose(c.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0)
            or c.properties["unit_string"].lower()!="volts" for c in channels
        ):
            raise ValueError(f"Unexpected channel or sample properties: {path}")
    acc = {c.path:WindowStats(BIN) for c in channels}
    qc = list(scan(path,on_chunk=lambda key,x: acc[key].push(x)))
    if not all(r["integrity_ok"] and r["time_compatible"] for r in qc):
        raise ValueError(f"Failed preflight: {path}")
    m,s = zip(*(a.result() for a in acc.values()))
    mean,sd = np.column_stack(m),np.column_stack(s)
    return mean,sd**2,qc


def extract(row):
    path = Path(row["source"])
    tag = row["tag"]
    target = MOMENTS/f"{tag}.npz"
    mean,var,qc = read_moments(path)
    with np.load(OUT/"cache"/f"{tag}.npz") as z:
        n = len(z["dc"])
        per_100ms = np.sqrt(var[:100*n].reshape(n,100,12).mean(axis=1)
                            + mean[:100*n].reshape(n,100,12).var(axis=1))
        np.testing.assert_allclose(per_100ms,np.hypot(z["rms"],z["slow"]),atol=1e-10,rtol=1e-9)
    np.savez_compressed(target,mean_v=mean,variance_v2=var)
    print(f"{tag}: {len(mean)} bins, 12 channels checked",flush=True)
    return dict(tag=tag,source=str(path),bins=len(mean),qc=qc)


def main():
    MOMENTS.mkdir(parents=True,exist_ok=True)
    rows = json.loads((OUT/"inventory.json").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(extract,rows))
    (DEST/"preflight.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__":
    main()
