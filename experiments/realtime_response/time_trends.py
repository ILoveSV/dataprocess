"""Display-only summaries of the raw voltage, separate from detector features."""
import math

import numpy as np


class TimeTrends:
    step_s = .01
    tau_s = 3.

    def __init__(self, fs, window_s):
        self.samples = round(self.step_s*fs)
        self.n = round(window_s/self.step_s)
        self.window_s = window_s
        self.last_end = self.last_maw = None
        self.tail = self.ewma = None

    @staticmethod
    def native(values):
        a = np.asarray(values).round(8).astype(object)
        a[~np.isfinite(values)] = None
        return a.tolist()

    def step(self, block, end, maw_row):
        count = len(block)
        if self.last_end is None or not math.isclose(end-self.last_end,self.window_s,abs_tol=1e-6):
            self.tail = np.full((count,9),np.nan)
            self.ewma = None
        self.last_end = end
        parts = block.reshape(count,self.n,self.samples)
        short = parts.mean(axis=2)
        short[~np.isfinite(short)] = np.nan
        history = np.concatenate((self.tail,short),axis=1)
        # Both means end on the same 10 ms grid and never use future samples.
        fast = np.stack([np.lib.stride_tricks.sliding_window_view(history[:,9-(size-1):],size,axis=1).mean(axis=2)
                         for size in (10,2)],axis=2)
        self.tail = history[:,-9:].copy()
        finite = np.isfinite(block).all(axis=1)
        levels = np.full((count,4),np.nan)
        if finite.any():
            x = block[finite]
            levels[finite] = np.stack((short[finite].mean(axis=1),np.median(x,axis=1),x.min(axis=1),x.max(axis=1)),axis=1)
        slow = None
        if maw_row and maw_row['end_s'] == end and end != self.last_maw:
            values = np.array([c['M_v'] for c in maw_row['channels']],dtype=float)
            if self.ewma is None or self.last_maw is None or not math.isclose(end-self.last_maw,1.,abs_tol=1e-6):
                self.ewma = values.copy()
            else:
                alpha = -math.expm1(-1/self.tau_s)
                self.ewma = np.where(np.isfinite(self.ewma),self.ewma+alpha*(values-self.ewma),values)
            self.last_maw = end
            slow = self.native(np.stack((values,self.ewma),axis=1))
        return dict(fast=self.native(fast),levels=self.native(levels),ewma=slow)
