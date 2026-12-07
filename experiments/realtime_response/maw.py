"""Causal background QC. It never gates a response detector."""
from collections import deque

import numpy as np


def native(a):
    return [float(v) if np.isfinite(v) else None for v in a]


def combine(means, rms):
    """Combine consecutive equal-length windows without retaining raw samples."""
    return np.stack((means.mean(0), np.sqrt((rms**2).mean(0)+means.var(0)),
                     rms.std(0, ddof=1)), axis=-1)


class MawQC:
    floors = np.array([50e-6, .001, .02])  # M V, log(A), log(W)
    minimum_reference = 5  # complete 1 s blocks per channel
    cutoff = 8.

    def __init__(self, dt=.1):
        self.n = round(1/dt)
        self.frame = deque(maxlen=self.n)
        self.learning = []
        self.center = self.scale = None
        self.output = None
        self.qc = []

    @staticmethod
    def transformed(value):
        return np.c_[value[:, 0], np.log(np.maximum(value[:, 1:], 1e-12))]

    def step(self, block, end, *, learn=False):
        finite = np.isfinite(block).all(axis=1)
        x = np.where(finite[:, None], block, 0.)
        lo, hi = x.min(axis=1), x.max(axis=1)
        flat = finite & (hi == lo)
        at_rail = finite & (np.maximum(abs(lo), abs(hi)) >= 9.95)
        mean, rms = x.mean(axis=1), x.std(axis=1)
        self.qc = [dict(mean_v=a, rms_v=b, flags=[k for k, flag in (
                   ("nonfinite", not f), ("flat", g), ("near_rail", h)) if flag])
                   for a,b,f,g,h in zip(native(np.where(finite,mean,np.nan)),
                     native(np.where(finite,rms,np.nan)), finite,flat,at_rail)]
        self.frame.append((mean, rms, finite & ~flat, finite & ~at_rail))
        if len(self.frame) != self.n:
            return self.output
        m,r,valid,off_rails = map(np.stack, zip(*self.frame))
        self.frame.clear()
        v = combine(m,r)
        v[~valid.all(axis=0)] = np.nan
        z = self.transformed(v)
        if learn:
            z[~off_rails.all(axis=0)] = np.nan
            self.learning.append(z)
        deviations = np.full_like(v, np.nan)
        if self.center is not None:
            deviations = (z-self.center)/self.scale
        valid_ref = np.isfinite(deviations).all(axis=1)
        normal = [i for i in range(len(v)) if i not in (7,10)]
        departures = np.any(np.abs(deviations)>self.cutoff, axis=1)
        flagged = [i+1 for i in normal if departures[i]]
        valid_count = int(valid_ref[normal].sum())
        state = ("calibrating" if learn else
                 "uncalibrated" if self.center is None or not np.isfinite(self.center).any() else
                 "insufficient" if valid_count<4 else
                 "deviation" if len(flagged)>=2 else "check_channel" if flagged else "compatible")
        self.output = dict(end_s=end,state=state,valid_count=valid_count,flagged=flagged,cutoff=self.cutoff,
                           channels=[dict(M_v=a,A_v=b,W_v=c,z=native(d),assessed=bool(g))
                              for (a,b,c),d,g in zip(map(native,v),deviations,valid_ref)])
        return self.output

    def freeze(self):
        self.center = self.scale = None
        if self.learning:
            x = np.stack(self.learning)
            self.center = np.full(x.shape[1:],np.nan)
            self.scale = np.full_like(self.center,np.nan)
            for i in range(x.shape[1]):
                z = x[:,i]
                z = z[np.isfinite(z).all(axis=1)]
                if len(z)<self.minimum_reference:
                    continue
                med = np.median(z,axis=0)
                self.center[i] = med
                self.scale[i] = np.maximum(self.floors,1.4826*np.median(abs(z-med),axis=0))
        self.learning.clear()
        self.frame.clear()
        self.output = None

    def reference_values(self):
        if self.center is None:
            return []
        values=self.center.copy()
        values[:,1:]=np.exp(values[:,1:])
        return [native(row) for row in values]
