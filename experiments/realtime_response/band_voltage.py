"""Causal signed voltage for dashboard display, separate from FFT RMS and detection."""
from collections import deque

import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi


class BandVoltage:
    def __init__(self, lo, hi, length, fs=400_000):
        self.fs=fs
        self.sos=butter(4,lo,"highpass",output="sos",fs=fs) if hi==fs/2 else butter(
            4,[lo,hi],"bandpass",output="sos",fs=fs)
        self.initial=sosfilt_zi(self.sos)
        self.state=None
        self.previous=None
        self.rows=deque(maxlen=length)

    def append(self,t,x):
        if not np.isfinite(x).all():
            self.state=self.previous=None
            self.rows.append((t,None,None,None))
            return
        if self.previous is None or abs(t-self.previous-len(x)/self.fs)>1e-6:
            self.state=self.initial*x[0]
        y,self.state=sosfilt(self.sos,x,zi=self.state)
        self.previous=t
        y*=1e6
        self.rows.append((t,round(float(y.min()),4),round(float(y.max()),4),
                          y[-round(.002*self.fs):].astype(np.float32)))

    def overview(self):
        return [[t,lo,hi] for t,lo,hi,_ in self.rows]

    def detail(self,t):
        row=min(self.rows,key=lambda row:abs(row[0]-t),default=None)
        if row is None or abs(row[0]-t)>.050001 or row[3] is None:
            return None
        at,_,_,values=row
        return dict(end_s=at,step_ms=1000/self.fs,values_uv=[round(float(v),4) for v in values])
