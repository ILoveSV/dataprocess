"""Archive time and spectral descriptors from full-rate seawater tank acquisitions."""
import json
from pathlib import Path
import re

import numpy as np
from nptdms import TdmsFile
from scipy.fft import rfft

from shape_preprocess import FS, WINDOW
from tdms_preflight import scan

RAW = Path("E:/水下信号探测/海试样件/海水环境水桶")
OUT = Path(__file__).resolve().parents[1] / "analysis/seawater_tank_20261126"
FREQ = np.arange(WINDOW//2+1)*10
BIN_START = np.arange(0,len(FREQ),10)
NARROW = [(3950,4050),(42190,42270)]
LOW_BANDS = [(20,100),(100,1000),(1000,20000),(20000,80000),(80000,200001)]
HANN = np.hanning(WINDOW+1)[:-1]
NORM = 20/(FS*np.dot(HANN,HANN))


class Windows:
    def __init__(self):
        self.tail = np.empty(0)
        self.spec_tail = np.empty((0,len(BIN_START)),dtype=np.float32)
        self.times = []
        self.spec = []

    def push(self, signal):
        x = np.concatenate((self.tail,signal)) if len(self.tail) else signal
        n = len(x)//WINDOW
        self.tail = x[n*WINDOW:].copy()
        if n==0:
            return
        y = x[:n*WINDOW].reshape(n,WINDOW)
        dc = y.mean(axis=1)
        z = y-dc[:,None]
        p = abs(rfft(z*HANN,axis=1))**2*NORM
        p[:,[0,-1]] *= .5
        bp = [p[:,(FREQ>=lo)&(FREQ<hi)].sum(axis=1) for lo,hi in NARROW+LOW_BANDS]
        self.times.append(np.column_stack([dc,np.sqrt(np.mean(z**2,axis=1)),y.min(axis=1),y.max(axis=1),
                                           abs(np.diff(y,axis=1)).max(axis=1),*bp]))
        spec = np.add.reduceat(p,BIN_START,axis=1).astype(np.float32)
        spec = np.concatenate((self.spec_tail,spec))
        whole = len(spec)//10*10
        self.spec_tail = spec[whole:].copy()
        if whole:
            self.spec.append(spec[:whole].reshape(-1,10,len(BIN_START)).mean(axis=1))

    def arrays(self):
        return np.concatenate(self.times),np.concatenate(self.spec)


def details(path):
    rel = path.relative_to(RAW)
    with TdmsFile.open(path) as td:
        g, = td.groups()
        ch = g.channels()
        props = [c.properties for c in ch]
        names = [p["NI_ChannelName"] for p in props]
        box, = {n.split("Mod")[0].split("-")[-1] for n in names}
        device = {"1855C19":"TC1","1B5105D":"TC2"}[box]
        expected = [f"cDAQ9188-{box}Mod{m}/ai{i}" for m in (1,2,3) for i in range(4)]
        if (names!=expected or not all(np.isclose(p["wf_increment"]*FS,1,rtol=1e-9,atol=0)
                                      for p in props)):
            raise ValueError(f"Unexpected device channel mapping or sample rate in {path}")
        start = props[0]["wf_start_time"] + np.timedelta64(8,"h")
        duration = len(ch[0])/FS
    angle = int(re.search(r"β-?(\d+)",str(rel)).group(1))
    return dict(source=str(path),rel=str(rel),tag=path.stem[:14],device=device,angle=angle,
                angle_label=next(s for s in rel.parts if "β" in s),
                distance=.1 if "0.1m" in str(rel) else 1.1 if device=="TC1" else 1.15,
                blank=any(s in {"空白","背景"} for s in rel.parts),
                start_local=str(start),duration=duration,size=path.stat().st_size,
                mtime=path.stat().st_mtime_ns,names=names)


def extract(meta, cache):
    path = Path(meta["source"])
    base = cache/meta["tag"]
    marker = base.with_suffix(".json")
    npz = base.with_suffix(".npz")
    if marker.is_file() and npz.is_file():
        recorded = json.loads(marker.read_text("utf-8"))
        if all(recorded[k]==meta[k] for k in ("size","mtime")):
            return
    acc = {}

    def collect(key,x):
        if key not in acc:
            acc[key] = Windows()
        acc[key].push(x)

    with TdmsFile.open(path) as td:
        g, = td.groups()
        order = [c.path for c in g.channels()]
    q = list(scan(path,on_chunk=collect))
    if len(q)!=12 or not all(r["integrity_ok"] and r["time_compatible"] for r in q):
        raise ValueError(f"Preflight failed: {path}")
    traces, spec = (np.stack(k,axis=1) for k in zip(*(acc[ch].arrays() for ch in order)))
    # Repeated values are recorded per channel; persistent voltage faults are flagged from the data.
    np.savez_compressed(npz,traces=traces,spec=spec,centers=FREQ[BIN_START]+45)
    meta = meta | {"quality":q}
    marker.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")


def main():
    cache = OUT/"cache"
    cache.mkdir(parents=True,exist_ok=True)
    entries = [details(p) for p in RAW.rglob("20261126*.tdms")]
    if not entries or len({r["tag"] for r in entries})!=len(entries):
        raise ValueError("Missing TDMS or duplicate acquisition tags")
    (OUT/"inventory.json").write_text(json.dumps(entries,ensure_ascii=False,indent=2),encoding="utf-8")
    for meta in sorted(entries,key=lambda r:(not r["blank"],r["device"]!="TC2",r["tag"])):
        print("START",meta["tag"],meta["device"],meta["angle_label"],meta["blank"],flush=True)
        extract(meta,cache)
        print("DONE",meta["tag"],flush=True)


if __name__=="__main__":
    main()
