"""Causal spectral-change replay; outputs response phenotypes, not physical sources."""
from dataclasses import dataclass

import numpy as np
from scipy.fft import rfft
from scipy.signal.windows import hann


@dataclass(frozen=True)
class Config:
    fs: int = 400_000
    window_s: float = .1
    target: tuple = (42_200, 42_260)
    neighborhood: tuple = (41_900, 42_550)
    sidebands: tuple = ((41_950, 42_150), (42_310, 42_510))
    scan_band_hz: int = 250
    scan_from_hz: int = 250
    scan_max_hz: int = 199_750
    baseline_min: int = 15
    confirm: int = 3
    gain_db: float = 4.
    side_db: float = 3.
    prominence_db: float = 6.
    scan_db: float = 6.
    scan_mad: float = 6.
    drift_hz: float = 30.
    stable_energy_db: float = 3.
    artifact_v: float = .25
    release: int = 5
    ch6_profile: bool = False


def ratio_db(a, b):
    return 10*np.log10(np.maximum(a,1e-30)/np.maximum(b,1e-30))


class SpectralChange:
    def __init__(self, config=Config()):
        self.cfg = config
        self.size = round(config.fs*config.window_s)
        self.f = np.fft.rfftfreq(self.size,1/config.fs)
        self.window = hann(self.size,sym=False)
        self.scale = 2/np.sum(self.window**2)/self.size
        self.target = (self.f>=config.target[0]) & (self.f<=config.target[1])
        self.local = (self.f>=config.neighborhood[0]) & (self.f<=config.neighborhood[1])
        self.side = np.logical_or.reduce([(self.f>=lo)&(self.f<=hi) for lo,hi in config.sidebands])
        if not (self.target.any() and self.side.any() and self.local.any()):
            raise ValueError("Sampling / window settings cannot resolve configured bands")
        edges = np.arange(config.scan_from_hz,min(self.f[-1],config.scan_max_hz)+1,config.scan_band_hz)
        self.bins = np.searchsorted(self.f,edges)
        self.edges = edges
        self.baseline = None
        self.pending = {}
        self.active = {}
        self.missed = {}
        self._last_end = None
        self.scan_limit = None
        self.last_target = []

    def features(self, block):
        if block.ndim!=2 or block.shape[1]!=self.size:
            raise ValueError("Expected channels x samples for exactly one complete window")
        finite = np.isfinite(block).all(axis=1)
        x = np.where(finite[:,None],block,0.)
        x -= x.mean(axis=1,keepdims=True)
        valid = finite & (np.ptp(x,axis=1)>0) & (abs(x).max(axis=1)<=self.cfg.artifact_v)
        p = abs(rfft(x*self.window,axis=1))**2*self.scale
        p[:,0] *= .5
        p[:,-1] *= .5
        return p, valid, finite

    def metrics(self,p):
        target=p[:,self.target].sum(axis=1)
        neighbors=np.median(p[:,self.side],axis=1)*self.target.sum()
        local=p[:,self.local].sum(axis=1)
        pl=p[:,self.local]
        peaks=self.f[self.local][np.argmax(pl,axis=1)]
        prominence=ratio_db(pl.max(axis=1),np.median(pl,axis=1))
        bins=self.bins
        coarse=np.add.reduceat(p,bins,axis=1)[:,:-1]
        return target,neighbors,local,peaks,prominence,coarse

    def calibrate(self, blocks):
        # A caller supplies a trusted background; testing never learns from future samples.
        collected, validity = [], []
        for block in blocks:
            p,valid,_=self.features(block)
            collected.append(self.metrics(p))
            validity.append(valid)
        if not collected:
            raise ValueError("No complete calibration windows")
        v=np.asarray(validity)
        base={}
        held_max=[]
        split=max(self.cfg.baseline_min,int(.7*len(v)))
        for ch in range(v.shape[1]):
            take=v[:,ch]
            if take.sum()<self.cfg.baseline_min:
                continue
            a=[np.asarray([row[i][ch] for row in collected])[take] for i in range(5)]
            # Whole-file calibration needs one channel's scan features at a time.
            z=10*np.log10(np.maximum(np.asarray([row[5][ch] for row in collected]),1e-30))
            coarse=z[take]
            coarse_med=np.median(coarse,axis=0)
            prominent=a[4]>=max(12.,self.cfg.prominence_db)
            peak_values=a[3][prominent]
            if len(peak_values)>=max(3,(take.sum()+1)//2):
                anchor=np.median(peak_values)
                if np.median(abs(peak_values-anchor))>self.cfg.drift_hz/2:
                    anchor=None
            else:
                anchor=None
            base[ch]=(tuple(np.median(x) for x in a[:3]),anchor,coarse_med,
                      1.4826*np.median(abs(coarse-coarse_med),axis=0))
            train=take.copy()
            train[split:]=False
            hold=take & ~train
            if train.sum()>=self.cfg.baseline_min and hold.sum()>=5:
                med=np.median(z[train],axis=0)
                mad=1.4826*np.median(abs(z[train]-med),axis=0)
                scale=np.maximum(self.cfg.scan_db,self.cfg.scan_mad*mad)
                held_max.extend(np.max(np.abs(z[hold]-med)/scale,axis=1))
        self.baseline=base
        self.scan_limit=max(1.,float(np.max(held_max))) if held_max else None
        self.pending.clear()
        self.active.clear()
        self.missed.clear()
        self._last_end=None

    def step(self, block, end, *, spectrum_sink=None):
        if self._last_end is not None and end<=self._last_end:
            raise ValueError("Window timestamps must strictly increase")
        if self._last_end is not None and end-self._last_end>1.5*self.cfg.window_s:
            self.pending.clear()
            self.active.clear()
            self.missed.clear()
        self._last_end=end
        p,valid,finite=self.features(block)
        t,s,w,peaks,prominence,coarse=self.metrics(p)
        self.last_target = [
            dict(rms_uv=float(np.sqrt(t[c])*1e6),peak_hz=float(peaks[c]),
                 gain_db=float(ratio_db(t[c],self.baseline[c][0][0]))
                 if valid[c] and self.baseline is not None and c in self.baseline else None)
            if keep else None for c,keep in enumerate(finite)]
        current, status = {}, []
        for c,usable in enumerate(valid):
            if not usable or self.baseline is None or c not in self.baseline:
                status.append("artifact_or_flat" if not usable else "uncalibrated")
                continue
            status.append("assessed")
            ref,anchor,med,mad=self.baseline[c]
            tg,sg,wg=[float(ratio_db(x[c],r)) for x,r in zip((t,s,w),ref)]
            lift=float(ratio_db(t[c],s[c]))
            shift=float(peaks[c]-anchor) if anchor is not None else None
            moved=shift is not None and prominence[c]>=max(12.,self.cfg.prominence_db) and abs(shift)>=self.cfg.drift_hz
            info=dict(channel=c+1,band_hz=self.cfg.target,peak_hz=float(peaks[c]),peak_shift_hz=shift,
                      target_rms_uv=float(np.sqrt(t[c])*1e6),target_db=tg,neighbor_db=sg,
                      neighborhood_db=wg,line_excess_db=lift)
            label=None
            if moved and abs(wg)<self.cfg.stable_energy_db:
                label="peak_drift"
            elif moved and abs(wg)>=self.cfg.gain_db:
                label="peak_drift_with_energy_change"
            elif tg>=self.cfg.gain_db and lift>=self.cfg.prominence_db and tg-sg>=3:
                label=("isolated_band_gain" if abs(sg)<self.cfg.side_db else
                       "line_and_neighbors_gain" if sg>=self.cfg.side_db else "line_gain_with_neighbor_loss")
            elif tg<=-self.cfg.gain_db and tg-sg<=-3 and abs(sg)<self.cfg.side_db:
                label="band_loss"
            elif tg>=self.cfg.gain_db and sg>=self.cfg.side_db:
                label="local_broadband_gain"
            self.last_target[c].update(neighbor_db=sg,line_excess_db=lift,peak_shift_hz=shift,
                                       window_kind=label)
            if label:
                current[c,label,-1]=dict(kind=label,**info)
            if (self.cfg.ch6_profile and c==5 and label=="isolated_band_gain"
                    and self.cfg.target[0]<=peaks[c]<=self.cfg.target[1]):
                current[c,"profile_ch6_42k",-1]=dict(kind="profile_ch6_42k",**info)
            # Inspect every coarse band; adjacent equal-sign bins share an interval.
            delta=10*np.log10(np.maximum(coarse[c],1e-30))-med
            multiplier = self.scan_limit if self.scan_limit is not None else 1.
            marks=np.where(abs(delta)>=multiplier*np.maximum(self.cfg.scan_db,self.cfg.scan_mad*mad),
                           np.sign(delta),0)
            overlap=(self.edges[:-1]<self.cfg.neighborhood[1]) & (self.edges[1:]>self.cfg.neighborhood[0])
            if label:
                marks[overlap]=0
            boundaries=np.r_[0,np.flatnonzero(np.diff(marks))+1,len(marks)]
            for lo,hi in zip(boundaries[:-1],boundaries[1:]):
                if not marks[lo]:
                    continue
                kind="candidate_band_gain" if marks[lo]>0 else "candidate_band_loss"
                strongest=lo+int(np.argmax(abs(delta[lo:hi])))
                for band in range(lo,hi):
                    current[c,kind,band]=dict(kind=kind,channel=c+1,
                        band_hz=(float(self.edges[lo]),float(self.edges[hi])),
                        candidate_db=float(delta[strongest]))
        events=[]
        previous=self.active
        self.active={}
        for key, record in current.items():
            n,first=self.pending.get(key,(0,end-self.cfg.window_s))
            self.pending[key]=(n+1,first)
            if n+1>=self.cfg.confirm:
                self.active[key]=record
                if key not in previous:
                    events.append(dict(**record,start_s=first,confirmed_s=end,source="undetermined",
                                       status="exploratory" if record["kind"].startswith("candidate_") else "rule_match"))
            elif key in previous:
                self.active[key]=record
            self.missed.pop(key,None)
        for key, record in previous.items():
            if key in current:
                continue
            misses=self.missed.get(key,0)+1
            if key[2]==-1 and misses<self.cfg.release:
                self.active[key]=record
                self.missed[key]=misses
            else:
                self.missed.pop(key,None)
                if key[2]==-1:
                    events.append(dict(**record,kind_end=record["kind"],start_s=end-misses*self.cfg.window_s,
                                       confirmed_s=end,source="undetermined",status="release"))
        self.pending={k:v for k,v in self.pending.items() if k in current}
        # Neighboring candidate bins share one outward report even though debounce is per bin.
        merged={(e["channel"],e["kind"],e["band_hz"]):e for e in events}
        if spectrum_sink is not None:
            spectrum_sink(end,p,finite,coarse,self.last_target,self.active,block)
        return status,list(merged.values())
