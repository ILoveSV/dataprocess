"""Rebuild display traces from already-played samples of a saved recording."""
from contextlib import closing
from collections import defaultdict

import numpy as np
from nptdms import TdmsFile
from scipy.fft import rfft

from .band_envelope import BandEnvelope, POWER_SCALE, SIZE, TAPER
from .band_voltage import BandVoltage
from .band_view import REFERENCE


def backfill(path,keys,first,last,names,length,cancelled):
    traces={key:(BandEnvelope(*key[1:],length,inclusive=key[1:]==REFERENCE),
                 BandVoltage(*key[1:],length)) for key in keys}
    by_channel=defaultdict(list)
    for key,pair in traces.items():
        by_channel[key[0]].append(pair)
    # Supply earlier samples to the causal filters where possible; never read past last.
    start=max(1,first-20)
    with closing(TdmsFile.open(path)) as td:
        group,=td.groups()
        channels=group.channels()
        if tuple(c.properties.get("NI_ChannelName",c.name) for c in channels)!=names:
            raise ValueError("记录的通道已变化")
        for tick in range(start,last+1,10):
            if cancelled():
                return {}
            count=min(10,last-tick+1)
            for ch,pairs in by_channel.items():
                raw=channels[ch].read_data(offset=(tick-1)*SIZE,length=count*SIZE)
                if len(raw)!=count*SIZE:
                    raise ValueError("已播放位置的原始采样不完整")
                for i,x in enumerate(raw.reshape(-1,SIZE)):
                    if cancelled():
                        return {}
                    end=(tick+i)/10
                    aligned=abs(rfft((x-x.mean())*TAPER))**2*POWER_SCALE if np.isfinite(x).all() else None
                    if aligned is not None:
                        aligned[[0,-1]]*=.5
                    overlap={} if len(pairs)>1 else None
                    for env,voltage in pairs:
                        env.append(end,x,aligned,overlap)
                        voltage.append(end,x)
    for env,voltage in traces.values():
        for rows in (env.fast,env.slow,voltage.rows,env.track.rows):
            while rows and rows[0][0]<(first-1)*.1+.001:
                rows.popleft()
    return traces
