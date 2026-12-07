"""Bounded dashboard history; never changes spectral detection rules."""
from collections import Counter, deque
from math import isfinite

import numpy as np

from .band_voltage import BandVoltage
from .band_envelope import BandEnvelope


REFERENCE=(42200,42260)
GRID=250
VARIATION_MIN_DB=1.
HISTORY_WINDOWS=2400
MAX_PANES=12


def selection(data):
    raw=data.get("bands",[])
    if not isinstance(raw,list) or len(raw)>MAX_PANES:
        raise ValueError("最多显示 12 个频带")
    keys=[]
    for r in raw:
        values=[r["channel"],r["low_hz"],r["high_hz"]]
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not isfinite(v)
               or int(v)!=v for v in values):
            raise ValueError("频带上下限使用整数 Hz")
        channel,lo,hi=map(int,values)
        if not (0<=channel<128 and 10<=lo<hi<=200000 and lo%10==hi%10==0):
            raise ValueError("频带须为 10–200000 Hz，上下限按 10 Hz 对齐")
        keys.append((channel,lo,hi))
    return list(dict.fromkeys(keys))


def coarse(lo,hi):
    return GRID<=lo<hi<=199750 and lo%GRID==hi%GRID==0


def points(rows):
    return [[t,None if not isfinite(v) else round(float(v),4)] for t,v in rows]


class BandView:
    def __init__(self,length=HISTORY_WINDOWS):
        self.length=length
        self.rows=deque(maxlen=length)
        self.requested=[]
        self.exact={}
        self.candidates={}
        self.variations={}
        self.reference_hits={}
        self.variation_tick=-1
        self.voltage={}
        self.envelope={}
        self.shared_channels=set()

    def configure(self,keys,*,snapshot=True):
        self.requested=keys
        self.exact={key:self.exact.get(key,deque(maxlen=self.length)) for key in keys
                    if key[1:]!=REFERENCE and not coarse(*key[1:])}
        self.voltage={key:self.voltage[key] if key in self.voltage else BandVoltage(*key[1:],self.length)
                      for key in keys}
        self.envelope={key:self.envelope[key] if key in self.envelope else BandEnvelope(
            *key[1:],self.length,inclusive=key[1:]==REFERENCE) for key in keys}
        self.shared_channels={ch for ch,n in Counter(ch for ch,_,_ in keys).items() if n>1}
        if snapshot:
            return self.snapshot()

    def append(self,t,p,finite,coarse_power,target,active,block=None):
        data=np.where(finite[:,None],coarse_power,np.nan).astype(np.float32)
        ref=[b["rms_uv"] if b is not None else np.nan for b in target]
        self.rows.append((t,data,ref))
        if block is not None:
            for (ch,_,_),trace in self.voltage.items():
                if ch<len(block):
                    trace.append(t,block[ch])
            cache={ch:{} for ch in self.shared_channels}
            for (ch,_,_),trace in self.envelope.items():
                if ch<len(block):
                    trace.append(t,block[ch],p[ch],cache.get(ch))
        tick=int((t+1e-9)//2)
        if tick!=self.variation_tick:
            self.variation_tick=tick
            self.update_variations()
        for (ch,lo,hi),history in self.exact.items():
            value=np.sqrt(p[ch,lo//10:hi//10].sum())*1e6 if ch<len(finite) and finite[ch] else np.nan
            history.append((t,value))
        seen=set()
        for (ch,kind,_),info in active.items():
            if kind in ("isolated_band_gain","line_and_neighbors_gain","line_gain_with_neighbor_loss","profile_ch6_42k"):
                gain=info.get("target_db")
                if tuple(info.get("band_hz",()))==REFERENCE and gain is not None and isfinite(gain):
                    self.reference_hits[ch]=max(self.reference_hits.get(ch,0.),round(float(gain),1))
            if not kind.startswith("candidate_band_"):
                continue
            lo,hi=map(int,info["band_hz"])
            key=ch,lo,hi
            if key in seen:
                continue
            seen.add(key)
            db=round(float(info["candidate_db"]),1)
            picks=self.candidates.setdefault(ch,{})
            old=picks.get((lo,hi))
            if not old or abs(db)>abs(old["db"]):
                picks[lo,hi]=dict(low_hz=lo,high_hz=hi,db=db)
            if len(picks)>8:
                del picks[min(picks,key=lambda span:abs(picks[span]["db"]))]

    def update_variations(self):
        # Compare 1 s averages across the recent record, separately from rule hits.
        count=min(len(self.rows)//10,60)
        if count<4:
            return
        recent=list(self.rows)[-count*10:]
        cubes=np.stack([row[1] for row in recent]).reshape(count,10,*recent[0][1].shape)
        good=np.isfinite(cubes).all(axis=(1,3))
        averages=cubes.mean(axis=1)
        reference=np.asarray([[np.nan if v is None else v*v for v in row[2]]
                              for row in recent]).reshape(count,10,-1).mean(axis=1)
        result={}
        for ch in range(averages.shape[1]):
            if good[:,ch].sum()<4:
                continue
            low,high=np.quantile(averages[good[:,ch],ch],[.2,.8],axis=0)
            spread=10*np.log10(np.maximum(high,1e-30)/np.maximum(low,1e-30))
            picks=[]
            for idx in np.argsort(-spread,kind="stable"):
                if spread[idx]<VARIATION_MIN_DB or len(picks)>=6:
                    break
                lo=int((idx+1)*GRID)
                if any(abs(lo-v["low_hz"])<=GRID for v in picks):
                    continue
                picks.append(dict(low_hz=lo,high_hz=lo+GRID,db=round(float(spread[idx]),1)))
            ref=reference[good[:,ch],ch]
            ref=ref[np.isfinite(ref)]
            if len(ref)>=4:
                a,b=np.quantile(ref,[.2,.8])
                db=10*np.log10(max(b,1e-18)/max(a,1e-18))
                if db>=VARIATION_MIN_DB:
                    picks.append(dict(low_hz=REFERENCE[0],high_hz=REFERENCE[1],db=round(float(db),1)))
            if picks:
                result[ch]=sorted(picks,key=lambda v:-v["db"])
        self.variations=result

    def snapshot(self,mode="legacy",after=0):
        series=[]
        tracks=None
        if mode=="track":
            tracks=[self.envelope[key].track.snapshot(after) for key in self.requested]
        elif mode in ("fast","slow"):
            series=[points((t,v) for t,v in getattr(self.envelope[key],mode) if t>=after) for key in self.requested]
        elif self.rows:
            times=[r[0] for r in self.rows]
            for key in self.requested:
                ch,lo,hi=key
                if ch>=len(self.rows[-1][2]):
                    series.append([])
                elif (lo,hi)==REFERENCE:
                    series.append(points(zip(times,(r[2][ch] for r in self.rows))))
                elif coarse(lo,hi):
                    a,b=(lo-GRID)//GRID,(hi-GRID)//GRID
                    series.append(points(zip(times,(np.sqrt(r[1][ch,a:b].sum())*1e6 for r in self.rows))))
                else:
                    series.append(points(self.exact[key]))
        return dict(keys=self.requested,series=series,mode=mode,tracks=tracks,
                    voltage=[] if mode=="track" else [self.voltage[key].overview() for key in self.requested],
                    candidates={ch:sorted(v.values(),key=lambda b:-abs(b["db"]))
                    for ch,v in self.candidates.items()},variations=self.variations,reference_hits=self.reference_hits)
