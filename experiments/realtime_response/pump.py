"""Opt-in pump profile built on the repository's phase-comb cancellation."""
from collections import deque
from pathlib import Path
import json

import numpy as np
from scipy.signal import welch
from scipy.special import expit
from .comb_backend import FS,load_comb

BANDS=((1000,20000),(20000,80000),(80000,200000))
CHANNELS=(5,6,7)


def train_v0(csv_path, destination, training_day):
    import pandas as pd
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import RobustScaler

    d=pd.read_csv(csv_path,dtype={"date":str}).query("date == @training_day")
    fields=[f"clean{i}_delta" for i in range(3)]
    y=d.state.str.startswith("RUN")
    if y.nunique()!=2:
        raise ValueError("Expected both STOP and RUN in training data")
    scaler=RobustScaler().fit(d[fields].to_numpy())
    model=LogisticRegression(max_iter=1000).fit(scaler.transform(d[fields].to_numpy()),y)
    artifact=dict(version="pump-tc2-v0",training_day=training_day,
                  center=scaler.center_.tolist(),scale=scaler.scale_.tolist(),
                  coef=model.coef_[0].tolist(),intercept=float(model.intercept_[0]),threshold=.5)
    with Path(destination).open("x",encoding="utf8") as f:
        json.dump(artifact,f,indent=2)


class Pump:
    def __init__(self,model_path,names):
        self.model=json.loads(Path(model_path).read_text("utf8"))
        if self.model["version"]!="pump-tc2-v0" or not all("1B5105D" in name.upper() for name in names):
            raise ValueError("This phase-comb model requires the identified TC2 400 kSa/s profile")
        self.fs=FS
        self.v2=load_comb()
        self.params=self.v2.Params()
        self.mask=np.asarray(CHANNELS)-1
        self.q=deque(maxlen=12)
        self.cal=[]
        self.reference=None
        self.previous=False
        self.last_features=None

    def powers(self,raw):
        v=self.v2
        raw=raw-np.median(raw,axis=1,keepdims=True)
        ok=np.isfinite(raw).all(axis=1)&(raw.std(axis=1)>1e-6)&(abs(raw).max(axis=1)<.25)
        f0s=[v.estimate_f0(x,self.fs,self.params)[0] if keep else np.nan for x,keep in zip(raw,ok)]
        steps={c:(v.step_candidates(v.demod_phase(x,f0,self.fs,self.params.step_demod_bw_hz),self.fs,self.params)
                   if np.isfinite(f0) else []) for c,x,f0 in zip(CHANNELS,raw,f0s)}
        resets=[r["n"] for r in v.fuse_steps(steps,self.fs,self.params,len(CHANNELS))]
        out=np.full((3,3),np.nan)
        for j,(x,f0) in enumerate(zip(raw,f0s)):
            if not np.isfinite(f0):
                continue
            clean,*_=v.cancel_comb_safe(x,f0,self.fs,resets,self.params)
            if v.robust_sigma(clean)>.3*np.std(x):
                continue
            f,p=welch(clean[40000:-40000],fs=self.fs,nperseg=40000)
            for k,(a,b) in enumerate(BANDS):
                keep=(f>=a)&((f<b) if b<200000 else (f<=b))
                out[j,k]=10*np.log10(max(p[keep].sum()*10,1e-30))
        return out

    def step(self,block,end,calibration=False):
        tick=round(end*10)
        pos=(tick-1)%50+1
        if pos==20:
            self.q.clear()
        if 20<=pos<=31:
            self.q.append(block[self.mask].copy())
        if pos!=50:
            return None,None
        self.last_features=None
        if len(self.q)!=12:
            return "incomplete_window",None
        x=self.powers(np.concatenate(tuple(self.q),axis=1))
        if calibration:
            self.cal.append(x)
            return "calibration",None
        if self.reference is None:
            return "uncalibrated_stop",None
        keep=np.isfinite(x-self.reference).all(axis=1)
        if keep.sum()<2:
            self.previous=False
            return "insufficient_channels",None
        z=np.median((x-self.reference)[keep],axis=0)
        p=float(expit(np.dot((z-self.model["center"])/self.model["scale"],self.model["coef"])+self.model["intercept"]))
        self.last_features=dict(score=p,threshold=self.model["threshold"],relative_band_db=z.tolist(),
                                channels=np.asarray(CHANNELS)[keep].tolist(),end_s=end)
        state=p>=self.model["threshold"]
        event=None
        if state and not self.previous:
            event=dict(kind="pump_running_candidate",start_s=end-5,confirmed_s=end,
                       model_score=p,channels=np.asarray(CHANNELS)[keep].tolist(),relative_band_db=z.tolist())
        self.previous=state
        return "run" if state else "stop",event

    def freeze(self):
        if not self.cal:
            return
        a=np.stack(self.cal)
        self.reference=np.full((3,3),np.nan)
        for c in range(3):
            keep=np.isfinite(a[:,c]).all(axis=1)
            if keep.sum()>=2:
                self.reference[c]=np.median(a[keep,c],axis=0)
