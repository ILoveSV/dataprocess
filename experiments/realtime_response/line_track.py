"""Display-only causal ridge, fixed-band and moving-band RMS."""
from base64 import b64encode
from collections import deque

import numpy as np
from scipy.signal import find_peaks


class LineTrack:
    bin_hz = 10
    radius_bins = 3
    max_step_hz = 25

    def __init__(self, lo, hi, length, *, inclusive=False):
        center=(lo+hi)/2
        span=min(650,(hi-lo)/2+180)
        self.start=max(0,int((center-span)//self.bin_hz))
        self.stop=min(20001,int(np.ceil((center+span)/self.bin_hz))+1)
        self.fixed=slice(lo//self.bin_hz,hi//self.bin_hz+int(inclusive))
        self.lo,self.hi=lo,hi
        self.inclusive=inclusive
        self.previous=None
        self.rows=deque(maxlen=length)

    def append(self, t, power):
        self.add_local(t, None if power is None else power[self.start:self.stop].copy(),
                       None if power is None else round(float(np.sqrt(power[self.fixed].sum())*1e6),4))

    def add_local(self, t, power, fixed):
        frequency=rms=None
        status="lost"
        if power is not None:
            floor=max(float(np.median(power)),1e-30)
            candidates=find_peaks(power)[0]
            candidates=candidates[power[candidates]>=100*floor]
            if self.previous is not None:
                candidates=candidates[abs((self.start+candidates)*self.bin_hz-self.previous)<=self.max_step_hz]
            if candidates.size:
                candidates=candidates[np.argsort(-power[candidates])]
                k=candidates[0]
                if candidates.size>1 and power[k]<2*power[candidates[1]]:
                    status="ambiguous"
                elif self.radius_bins<=k<len(power)-self.radius_bins:
                    a,b,c=np.log(np.maximum(power[k-1:k+2],1e-30))
                    curvature=a-2*b+c
                    offset=.5*(a-c)/curvature if curvature<0 else 0.
                    frequency=(self.start+k+offset)*self.bin_hz
                    self.previous=frequency
                    r=self.radius_bins
                    rms=round(float(np.sqrt(power[k-r:k+r+1].sum())*1e6),4)
                    inside=self.lo<=frequency and (frequency<self.hi or self.inclusive and frequency==self.hi)
                    status="locked" if inside else "outside"
        self.rows.append((t,None if frequency is None else round(float(frequency),3),fixed,rms,status,power))

    def snapshot(self, after):
        rows=[row for row in self.rows if row[0]>=after]
        result=dict(from_hz=self.start*self.bin_hz,to_hz=(self.stop-1)*self.bin_hz,bin_hz=self.bin_hz,
                    rows=[r[:5] for r in rows],heat=None)
        if rows:
            # Limit transport size while keeping the strongest pixel in each time bin.
            source=np.array([np.zeros(self.stop-self.start) if r[-1] is None else r[-1] for r in rows])
            step=max(1,int(np.ceil(len(rows)/320)))
            cols=np.arange(0,len(rows),step)
            peaks=np.maximum.reduceat(source,cols,axis=0)
            colors=np.rint(np.clip((10*np.log10(np.maximum(peaks,1e-30))+160)*2,0,255)).astype(np.uint8)
            result["heat"]=dict(width=len(cols),height=source.shape[1],step_s=step/10,
                                time=[rows[k][0] for k in cols],data=b64encode(colors.tobytes()).decode("ascii"))
        return result
