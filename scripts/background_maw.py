"""Shared M/A/W definitions for fixed 10 s original-rate background records."""
from pathlib import Path

import numpy as np
from nptdms import TdmsFile

from shape_preprocess import FS, WINDOW, WindowStats
from tdms_preflight import scan

SECONDS = 10
METRICS = ("M","A","W")
CHASSIS = {"TC1":"1855C19","TC2":"1B5105D"}


def prefix_windows(path,detector):
    path = Path(path)
    n = SECONDS*FS
    with TdmsFile.open(path) as td:
        group, = td.groups()
        channels = group.channels()
        expected = [f"cDAQ9188-{CHASSIS[detector]}Mod{m}/ai{i}"
                    for m in (1,2,3) for i in range(4)]
        if [c.properties.get("NI_ChannelName",c.name) for c in channels]!=expected or any(
            len(c)<n or not np.isclose(c.properties["wf_increment"]*FS,1,atol=0,rtol=1e-9)
            or c.properties["unit_string"].lower() not in ("volts","v") for c in channels
        ):
            raise ValueError(f"Unexpected TDMS metadata: {path}")
    stats = {c.path:WindowStats() for c in channels}
    remain = dict.fromkeys(stats,n)

    def take(key,x):
        length = min(len(x),remain[key])
        if length:
            stats[key].push(x[:length])
            remain[key] -= length

    qc = list(scan(path,on_chunk=take))
    if len(qc)!=len(expected) or any(remain.values()) or any(
        not x["integrity_ok"] or not x["time_compatible"] for x in qc
    ):
        raise ValueError(f"TDMS preflight failed: {path}")
    means,rms = zip(*(a.result() for a in stats.values()))
    return np.column_stack(means),np.column_stack(rms),qc


def indicators(mean,rms):
    if mean.shape!=rms.shape or mean.shape!=(SECONDS*FS//WINDOW,12):
        raise ValueError("Expected 100 complete 0.1 s windows for all 12 channels")
    return np.column_stack((mean.mean(0),np.sqrt(np.mean(rms**2,axis=0)+mean.var(0)),
                            rms.std(0,ddof=1)))
