"""Display-only 25 ms updates with a 100 ms Hann estimate and anti-alias path."""
from collections import deque

import numpy as np
from scipy.fft import rfft
from scipy.signal import butter, sosfilt, sosfilt_zi
from scipy.signal.windows import hann

from .line_track import LineTrack


SIZE=40_000
HOP=10_000
TAPER=hann(SIZE,sym=False)
POWER_SCALE=2/(SIZE*np.sum(TAPER**2))
SLOW_FILTER=butter(6,3.,fs=40,output="sos")
SLOW_INITIAL=sosfilt_zi(SLOW_FILTER)


class BandEnvelope:
    def __init__(self,lo,hi,length,inclusive=False):
        self.band=slice(lo//10,hi//10+int(inclusive))
        self.fast=deque(maxlen=length*4)
        self.slow=deque(maxlen=length)
        self.previous=self.last=self.state=None
        self.track=LineTrack(lo,hi,length,inclusive=inclusive)

    def append(self,t,x,aligned,overlap_cache=None):
        tick=round(t*40)
        valid=bool(np.isfinite(x).all())
        self.track.append(t,aligned if valid else None)
        if self.last is None or tick-self.last!=4:
            self.previous=self.state=None
        self.last=tick
        if not valid:
            self.previous=self.state=None
            self.fast.append((t,np.nan))
            self.slow.append((t,np.nan))
            return
        powers=[aligned[self.band].sum()]
        if self.previous is not None:
            if overlap_cache is not None and "power" in overlap_cache:
                p=overlap_cache["power"][:,self.band]
            else:
                joined=np.concatenate((self.previous,x))
                views=np.stack([joined[k:k+SIZE] for k in (HOP,HOP*2,HOP*3)])
                views-=views.mean(axis=1,keepdims=True)
                z=rfft(views*TAPER,axis=1)
                if overlap_cache is None:
                    p=abs(z[:,self.band])**2*POWER_SCALE
                else:
                    overlap_cache["power"]=abs(z)**2*POWER_SCALE
                    p=overlap_cache["power"][:,self.band]
            powers=[*p.sum(axis=1),*powers]
        self.previous=x.copy()
        for i,power in enumerate(powers,tick-len(powers)+1):
            self.fast.append((i/40,np.sqrt(power)*1e6))
        if self.state is None:
            self.state=SLOW_INITIAL*powers[0]
        smooth,self.state=sosfilt(SLOW_FILTER,powers,zi=self.state)
        self.slow.append((t,np.sqrt(max(0.,smooth[-1]))*1e6))
