"""Time-domain response branches sharing calibrated voltage windows."""
from collections import deque

import numpy as np


class Morphology:
    def __init__(self,cfg):
        self.cfg=cfg
        self.ms=cfg.fs//1000
        self.cal=[]
        self.ref=None
        self.last=None
        self.last_pulse=-np.inf
        self.recent_pulses=deque()
        self.last_train=-np.inf
        self.dips={}
        self.unknown={}

    def features(self,x):
        v=np.isfinite(x).all(axis=1)&(np.ptp(x,axis=1)>1e-6)
        x=np.where(v[:,None],x,0)
        prev=x[:,0] if self.last is None else np.where(np.isfinite(self.last),self.last,x[:,0])
        dv=abs(np.diff(x,axis=1,prepend=prev[:,None]))
        self.last=np.where(v,x[:,-1],np.nan)
        return x, v, dv.reshape(len(v),-1,self.ms).max(-1), x.mean(1), x.std(1)

    def learn(self,block):
        _,v,d,m,r=self.features(block)
        self.cal.append((v,d,m,r))

    def freeze(self):
        if not self.cal:
            return
        valid=np.stack([r[0] for r in self.cal])
        channels=valid.sum(0)>=10
        nc=valid.shape[1]
        dc=np.zeros(nc)
        dc_mad=np.full(nc,np.inf)
        rms=np.ones(nc)
        rms_mad=np.full(nc,np.inf)
        edge=np.full(nc,np.inf)
        for ch in np.flatnonzero(channels):
            rows=[r for r in self.cal if r[0][ch]]
            m=np.array([r[2][ch] for r in rows])
            z=np.log(np.maximum([r[3][ch] for r in rows],1e-12))
            dc[ch],lr=np.median(m),np.median(z)
            dc_mad[ch]=max(.001,1.4826*np.median(abs(m-dc[ch])))
            rms[ch]=np.exp(lr)
            rms_mad[ch]=max(.035,1.4826*np.median(abs(z-lr)))
            edge[ch]=max(.002,np.quantile(np.concatenate([r[1][ch] for r in rows]),.99))
        self.ref=(channels,dc,dc_mad,rms,rms_mad,edge)
        self.last=None
        self.cal.clear()

    def step(self,block,end,explained=()):
        if self.ref is None:
            return dict(pulse="uncalibrated",dip="uncalibrated",unknown="uncalibrated"),[]
        use,dc,dm,rms,rm,edge=self.ref
        x,ok,d,m,r=self.features(block)
        use=use&ok
        begin=end-self.cfg.window_s
        events=[]
        accounted=set(explained)
        hit=(d>edge[:,None]*5)&(d>.02)&use[:,None]
        for j in np.flatnonzero(hit.sum(axis=0)>=3):
            t=begin+j*.001
            if t-self.last_pulse>.02:
                chs=(np.flatnonzero(hit[:,j])+1).tolist()
                events.append(dict(kind="synchronous_transient",channels=chs,start_s=t,
                                   confirmed_s=end,peak_step_v=float(d[:,j].max())))
                while self.recent_pulses and self.recent_pulses[0]<t-1.:
                    self.recent_pulses.popleft()
                self.recent_pulses.append(t)
                if len(self.recent_pulses)>=3 and t-self.last_train>1.:
                    events.append(dict(kind="synchronous_train",channels=chs,
                                       start_s=self.recent_pulses[0],confirmed_s=end,
                                       clusters_in_1s=len(self.recent_pulses)))
                    self.last_train=t
            self.last_pulse=t
            accounted.update(np.flatnonzero(hit[:,j])+1)
        for c in range(len(ok)):
            if not use[c]:
                self.dips.pop(c,None)
                self.unknown.pop(c,None)
                continue
            down=x[c]<dc[c]-1.
            edges=np.flatnonzero(np.diff(np.r_[False,down,False]))
            spans=edges[1::2]-edges[::2]
            starts=edges[::2][spans>=3]
            activity=self.dips.setdefault(c,deque())
            while activity and activity[0]<begin-.5:
                activity.popleft()
            was=len(activity)>=2
            for j in starts:
                t=begin+j/self.cfg.fs
                if (not activity or t-activity[-1]>=.001) and not (j==0 and activity):
                    activity.append(t)
            if len(activity)>=2:
                accounted.add(c+1)
                if not was:
                    events.append(dict(kind="repeated_voltage_dips",channel=c+1,start_s=activity[0],
                         confirmed_s=end,depth_v=float(dc[c]-x[c].min()),down_fraction=float(down.mean())))
            score=max(abs(m[c]-dc[c])/dm[c],abs(np.log(max(r[c],1e-12)/rms[c]))/rm[c])
            if score<8 or c+1 in accounted:
                self.unknown.pop(c,None)
            else:
                self.unknown[c]=self.unknown.get(c,0)+1
                if self.unknown[c]==5:
                    events.append(dict(kind="unknown_deviation",channel=c+1,start_s=end-.5,
                                       confirmed_s=end,robust_score=float(score)))
        quality="assessed" if use.any() else "no_valid_channel"
        return dict(pulse=quality if use.sum()>=3 else "insufficient_channels",
                    dip=quality,unknown=quality),events
