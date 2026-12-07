"""Extract dated battery records using the common TDMS preflight and raw Hann PSD."""

import argparse
import json
from pathlib import Path

import numpy as np
from nptdms import TdmsFile
from scipy import fft, signal

from battery_reference_spectra import FS, SIZE
from tdms_preflight import scan


ROOT = Path("E:/水下信号探测/海试样件/403测试-距离1.63m")
DEST = Path(__file__).resolve().parents[1] / "analysis" / "battery_haishi_20261125"
DATE = "20261125"
CENTERS = np.arange(4,SIZE//2-3,3)
LOCAL = slice(4180,4271)
WINDOW = signal.windows.hann(SIZE,sym=False)
NORM = 20/(FS*np.dot(WINDOW,WINDOW))
CHASSIS = {"1855C19":"TC1","1B5105D":"TC2"}


class SpectralWindows:
    def __init__(self):
        self.tail = np.empty(0)
        self.local = []
        self.wide = []
        self.dc = []
        self.rms = []

    def push(self,x):
        data = np.concatenate((self.tail,x))
        n = len(data)//SIZE
        self.tail = data[n*SIZE:].copy()
        if n==0:
            return
        x = data[:n*SIZE].reshape(n,SIZE)
        m = x.mean(axis=1)
        centered = x-m[:,None]
        self.dc.extend(m)
        self.rms.extend(np.sqrt((centered**2).mean(1)))
        p = abs(fft.rfft(centered*WINDOW,axis=1,workers=1))**2*NORM
        self.local.append(p[:,LOCAL].astype(np.float32))
        wide = sum(p[:,CENTERS+i] for i in range(-3,4))
        self.wide.append(wide.astype(np.float32))

    def finish(self):
        p = np.concatenate(self.wide)
        n = len(p)//5
        block = p[:n*5].reshape(n,5,-1).mean(1)
        # Store time dynamics relative to each file's own mean-band power.
        db = 10*np.log10(np.maximum(block,np.finfo(np.float32).tiny))
        ref = np.median(db,axis=0)
        rel = np.rint(np.clip((db-ref)*100,-32767,32767)).astype(np.int16)
        return np.asarray(self.dc), np.asarray(self.rms), np.concatenate(self.local), rel, ref


def details(path,root):
    rel = path.relative_to(root).as_posix()
    with TdmsFile.open(path) as td:
        g, = td.groups()
        channels = g.channels()
        names = [c.properties["NI_ChannelName"] for c in channels]
        chassis = {n.split("Mod")[0].split("-")[-1].upper() for n in names}
        device = CHASSIS[chassis.pop()]
        start = channels[0].properties["wf_start_time"]
        local = start+np.timedelta64(8,"h")
        assert np.datetime_as_string(local,unit="D")=="2026-11-25"
        assert len(channels)==12 and all(np.isclose(c.properties["wf_increment"]*FS,1) for c in channels)
        dur = len(channels[0])/FS
        assert not td.file_status.incomplete_final_segment
        paths = [c.path for c in channels]
    return dict(tag=path.stem[:14],source=str(path),condition=rel.rsplit("/",1)[0],device=device,
                background=("背景" in path.parent.name),start_local=str(local),duration=dur,
                names=names,bytes=path.stat().st_size),paths


def extract(path,root,meta,paths):
    workers = {p:SpectralWindows() for p in paths}
    q = list(scan(path,on_chunk=lambda key,x: workers[key].push(x)))
    if not all(r["integrity_ok"] and r["time_compatible"] for r in q):
        raise ValueError(f"TDMS preflight failed: {path}")
    dc,rms,local,wide,offset = (np.stack(x,axis=1) for x in zip(*(w.finish() for w in workers.values())))
    meta["longest_equal_points"] = [r["longest_equal_points"] for r in q]
    # For 0.1 s windows the centered band power uses 7 bins times 10 Hz.
    meta["n_100ms"] = len(dc)
    out = DEST/"cache"/meta["tag"]
    np.savez(out.with_suffix(".npz"), dc=dc,rms=rms,local=local,wide=wide,offset=offset,
             centers_hz=CENTERS*10,local_hz=np.arange(LOCAL.start,LOCAL.stop)*10)
    out.with_suffix(".json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--limit",type=int)
    args = parser.parse_args()
    (DEST/"cache").mkdir(parents=True,exist_ok=True)
    files = sorted(args.root.rglob(f"{DATE}*.tdms"))
    if not files:
        raise FileNotFoundError(args.root)
    records = [(p,*details(p,args.root)) for p in files]
    assert len({m["tag"] for _,m,_ in records})==len(records)
    (DEST/"inventory.json").write_text(json.dumps([m for _,m,_ in records],ensure_ascii=False,indent=2),encoding="utf-8")
    # Round-robin across conditions to get an early view without pooling devices.
    groups = {}
    for record in records:
        groups.setdefault(record[1]["condition"],[]).append(record)
    sequenced = [group[i] for i in range(max(map(len,groups.values()))) for group in groups.values() if i<len(group)]
    done = 0
    for path,meta,paths in sequenced:
        base = DEST/"cache"/meta["tag"]
        if base.with_suffix(".json").exists():
            cached = json.loads(base.with_suffix(".json").read_text("utf-8"))
            assert cached["bytes"]==meta["bytes"] and base.with_suffix(".npz").exists()
        else:
            extract(path,args.root,meta,paths)
            done += 1
            print(meta["tag"],meta["device"],meta["condition"],round(meta["duration"],2),flush=True)
        if args.limit is not None and done>=args.limit:
            break


if __name__=="__main__":
    main()
