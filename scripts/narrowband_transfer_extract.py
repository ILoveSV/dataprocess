"""Full-record 10 Hz spectra with existing TDMS preflight, for transferred searches."""
import argparse
import json
from pathlib import Path

import numpy as np
from nptdms import TdmsFile
from scipy import fft, signal

from tdms_preflight import scan

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"analysis"/"narrowband_transfer_20261124"
FS=400000
SIZE=40000


class SpectrumAccumulator:
    def __init__(self, average=10):
        self.average=average
        self.carry=np.empty(0)
        self.spectra=[]
        self.means=[]
        self.variances=[]
        self.epoch=[]
        self.window=signal.windows.hann(SIZE,sym=False)
        self.norm=2/(FS*np.dot(self.window,self.window))

    def push(self,x):
        a=np.concatenate((self.carry,x))
        n=len(a)//SIZE
        self.carry=a[n*SIZE:].copy()
        if not n:
            return
        windows=a[:n*SIZE].reshape(n,SIZE)
        means=windows.mean(1)
        self.means.extend(means)
        self.variances.extend(windows.var(1))
        z=fft.rfft((windows-means[:,None])*self.window,axis=1)
        p=abs(z)**2*self.norm
        p[:,[0,-1]]/=2
        for row in p:
            self.epoch.append(row)
            if len(self.epoch)==self.average:
                self.spectra.append(np.mean(self.epoch,axis=0).astype("float32"))
                self.epoch=[]


def extract(path,case):
    dest=OUT/"electro"/"cache"/case
    if (dest/"COMPLETE").exists():
        return
    dest.mkdir(parents=True,exist_ok=True)
    td=TdmsFile.read_metadata(path)
    group,=td.groups()
    channels=group.channels()
    if len(channels)!=12 or any(not np.isclose(c.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0) for c in channels):
        raise ValueError("Unexpected channel layout or rate")
    acc={c.path:SpectrumAccumulator() for c in channels}
    qc=list(scan(path,on_chunk=lambda key,x:acc[key].push(x)))
    (dest/"preflight.json").write_text(json.dumps(qc,ensure_ascii=False,indent=2),encoding="utf-8")
    if not all(q["integrity_ok"] and q["time_compatible"] for q in qc):
        raise ValueError(f"Preflight failed: {case}")
    arrays=list(acc.values())
    p=np.stack([a.spectra for a in arrays],axis=1)
    mean=np.column_stack([a.means for a in arrays])
    var=np.column_stack([a.variances for a in arrays])
    np.savez_compressed(dest/"spectra.npz",psd=p,frequency_hz=np.arange(p.shape[-1])*10,
                        mean=mean,variance=var,time_s=np.arange(len(p))+.5)
    meta=dict(case=case,source=str(path),source_bytes=path.stat().st_size,
              duration_s=len(channels[0])/FS,channels=[c.name for c in channels],
              start_time=str(channels[0].properties["wf_start_time"]),full_seconds=len(p),
              channel_mean_v=mean.mean(0).tolist(),channel_rms_v=np.sqrt(var.mean(0)+mean.var(0)).tolist())
    (dest/"metadata.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
    (dest/"COMPLETE").write_text("full-record 0.1 s Hann PSD, aggregated to 1 s\n",encoding="utf-8")
    print(f"{case}: {len(p)} seconds, preflight passed",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path("E:/cjn/26.11.10"))
    args=parser.parse_args()
    for case in ("back-to3v5ma","3v5ma2min","35ma"):
        path,=(args.root/case).glob("*.tdms")
        extract(path,case)


if __name__=="__main__":
    main()
