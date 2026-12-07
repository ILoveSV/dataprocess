"""Read-only whole-record analysis independent of the playback cursor."""
from collections import OrderedDict, deque
from contextlib import closing
from threading import Event, Lock, Thread
import math

import numpy as np
from nptdms import TdmsFile
from scipy.fft import rfft

from .band_envelope import POWER_SCALE, SIZE, TAPER
from .band_view import GRID, selection
from .detector import Config, SpectralChange
from .replay import windows


MAX_CACHE_BYTES=128*1024**2
MAX_PINS=6
FREQUENCY_HZ=200000
BIN_COUNT=FREQUENCY_HZ//GRID


def rms_points(values,start,end,step,limit=1800,*,duration=math.inf):
    """Retain extrema when a time interval has more samples than screen points."""
    if end<=start:
        return []
    step_rows=max(1,math.ceil((end-start)/limit))
    out=[]
    for i in range(start,end,step_rows):
        v=values[i:min(i+step_rows,end)]
        good=v[np.isfinite(v)]
        if good.size:
            if step_rows==1:
                out.append([round(min(duration,(i+1)*step),6),round(float(v[0])*1e6,4)])
            else:
                for j in sorted({int(np.nanargmin(v)),int(np.nanargmax(v))}):
                    out.append([round(min(duration,(i+j+1)*step),6),round(float(v[j])*1e6,4)])
        else:
            out.append([round(min(duration,(i+1)*step),6),None])
    return out


class OfflineJob:
    def __init__(self,path,session):
        self.path,self.session=path,session
        self.cfg=Config()
        self.lock,self.stop=Lock(),Event()
        self.status="loading"
        self.names=()
        self.total=self.elapsed=self.rows=self.block_count=0
        self.group=1
        self.error=None
        self.power=None
        self.exact=OrderedDict()
        self.frames=OrderedDict()
        self.errors={}
        self.pending=deque()
        self.working=None
        self.exact_worker=None
        self.worker=Thread(target=self.run,daemon=True)

    @property
    def step(self):
        return self.cfg.window_s*self.group

    @property
    def duration(self):
        return self.block_count*self.cfg.window_s

    def state(self):
        with self.lock:
            return dict(session=self.session,input=str(self.path),status=self.status,error=self.error,
                        channels=list(self.names),duration_s=round(self.duration,6) if self.status=="ready" else self.total,
                        record_s=self.total,processed_s=self.elapsed,step_s=self.step,grid_hz=GRID)

    def run(self):
        try:
            with TdmsFile.open(self.path) as td:
                group,=td.groups()
                channels=group.channels()
                count=len(channels)
                if not count:
                    raise ValueError("TDMS 不含采样通道")
                self.total=len(channels[0])/self.cfg.fs
                self.block_count=len(channels[0])//SIZE
            if not self.block_count:
                raise ValueError("记录不足一个 0.1 s 分析窗")
            cells=max(1,min(50000,MAX_CACHE_BYTES//max(1,4*count*BIN_COUNT)))
            self.group=max(1,math.ceil(self.block_count/cells))
            self.rows=math.ceil(self.block_count/self.group)
            power=np.empty((self.rows,count,BIN_COUNT),dtype=np.float32)
            summed=np.zeros((count,BIN_COUNT))
            detector=SpectralChange(self.cfg)
            seen=0
            with closing(windows(self.path,self.cfg)) as source:
                self.names=tuple(next(source))
                for seen,(end,block) in enumerate(source,1):
                    if self.stop.is_set():
                        raise InterruptedError("已停止分析")
                    p,_,finite=detector.features(block)
                    coarse=p[:,:-1].reshape(count,BIN_COUNT,GRID//10).sum(axis=2)
                    summed+=np.where(finite[:,None],coarse,np.nan)
                    if seen%self.group==0 or seen==self.block_count:
                        power[(seen-1)//self.group]=summed/((seen-1)%self.group+1)
                        summed.fill(0)
                    if seen%10==0:
                        self.elapsed=end
            if seen!=self.block_count:
                raise ValueError("记录长度在扫描期间改变，请选已结束的 TDMS")
            with self.lock:
                if self.stop.is_set():
                    raise InterruptedError("已停止分析")
                self.power=power
                self.elapsed=self.duration
                self.status="ready"
        except Exception as exc:
            with self.lock:
                self.status="stopped" if self.stop.is_set() else "error"
                self.error=None if self.stop.is_set() else str(exc) or type(exc).__name__

    def _interval(self,data):
        lo,hi=float(data["start"]),float(data["end"])
        if not math.isfinite(lo) or not math.isfinite(hi) or lo<0 or hi<=lo or hi>self.duration+1e-5:
            raise ValueError("分析时间窗超出有效记录范围")
        start=max(0,math.floor(lo/self.step+1e-8))
        end=min(self.rows,max(start+1,math.ceil(hi/self.step-1e-8)))
        return start,end

    def _channel(self,ch):
        if isinstance(ch,bool) or not isinstance(ch,int) or not 0<=ch<len(self.names):
            raise ValueError("无效分析通道")

    def spectrum(self,data):
        if self.status!="ready":
            return dict(status=self.status)
        channel=data["channel"];self._channel(channel)
        time,lo,hi=(float(data[k]) for k in ("time","low_hz","high_hz"))
        if not 0<=time<=self.duration+1e-5 or not 0<=lo<hi<=FREQUENCY_HZ:
            raise ValueError("时刻或频率范围无效")
        i=min(self.block_count-1,max(0,round(time/self.cfg.window_s)-1))
        key=channel,i
        with self.lock:
            power=self.frames.get(key)
            if power is not None:self.frames.move_to_end(key)
        if power is None:
            with TdmsFile.open(self.path) as td:
                group,=td.groups()
                raw=group.channels()[channel].read_data(offset=i*SIZE,length=SIZE)
            if len(raw)!=SIZE:
                raise ValueError("记录长度改变，无法读取完整频谱窗")
            power=abs(rfft((raw-raw.mean())*TAPER))**2*(POWER_SCALE/10)
            power[[0,-1]]*=.5
            with self.lock:
                self.frames[key]=power
                while len(self.frames)>32:self.frames.popitem(last=False)
        first,last=math.ceil(lo/10),math.floor(hi/10)+1
        stride=max(1,math.ceil((last-first)/1400))
        bins=np.arange(first,last,stride)
        if stride>1 and len(bins):
            offsets=np.arange(stride)
            indices=np.minimum(bins[:,None]+offsets,last-1)
            bins=indices[np.arange(len(bins)),np.argmax(power[indices],axis=1)]
        values=power[bins]
        db=10*np.log10(np.maximum(values,1e-30))
        return dict(status="ready",points=[[int(k)*10,round(float(v),2) if math.isfinite(v) else None]
                                          for k,v in zip(bins,db)],step_hz=stride*10,
                    interval=[round(i*self.cfg.window_s,6),round((i+1)*self.cfg.window_s,6)])

    def inspect(self,data):
        if self.status!="ready":
            return dict(status=self.status)
        start,end=self._interval(data)
        channel=data["channel"];self._channel(channel)
        keys=selection(data)
        if len(keys)>MAX_PINS+1:
            raise ValueError("最多固定六组频带")
        for ch,_,_ in keys:
            self._channel(ch)
        region=self.power[start:end,channel]
        good=np.isfinite(region).all(axis=1)
        if good.any():
            weights=np.minimum(self.group,self.block_count-self.group*np.arange(start,end))
            peak=np.average(region[good],axis=0,weights=weights[good])
        else:
            peak=None
        psd=(10*np.log10(np.maximum(peak/GRID,1e-30))).round(2).tolist() if peak is not None else [None]*BIN_COUNT
        out=[]
        for key in keys:
            ch,lo,hi=key
            if lo%GRID==0 and hi%GRID==0:
                values=np.sqrt(self.power[:,ch,lo//GRID:hi//GRID].sum(axis=1,dtype=float))
            else:
                values=self.request_exact(key)
            if values is None:
                out.append(dict(key=key,status="error" if key in self.errors else "loading",error=self.errors.get(key)))
            else:
                x=values[start:end]*1e6
                x=x[np.isfinite(x)]
                q=np.quantile(x,[.1,.5,.9]).round(4).tolist() if x.size else [None,None,None]
                out.append(dict(key=key,status="ready",points=rms_points(values,start,end,self.step,duration=self.duration),q=q))
        overview=None
        if data.get("overview"):
            overview=rms_points(np.sqrt(self.power[:,channel].sum(axis=1,dtype=float)),0,self.rows,self.step,1000,duration=self.duration)
        return dict(status="ready",psd=psd,bands=out,overview=overview,interval=[start*self.step,min(self.duration,end*self.step)])

    def request_exact(self,key):
        with self.lock:
            if key in self.exact:
                self.exact.move_to_end(key)
                return self.exact[key]
            if key not in self.errors and key!=self.working and key not in self.pending:
                if len(self.pending)>=MAX_PINS+1:
                    self.pending.popleft()
                self.pending.append(key)
                if self.exact_worker is None:
                    self.exact_worker=Thread(target=self.run_exact,daemon=True)
                    self.exact_worker.start()
        return None

    def run_exact(self):
        while not self.stop.is_set():
            with self.lock:
                if not self.pending:
                    self.exact_worker=None
                    return
                key=self.working=self.pending.popleft()
            try:
                values=self.exact_band(*key)
                with self.lock:
                    self.exact[key]=values
                    while len(self.exact)>24:
                        self.exact.popitem(last=False)
            except Exception as exc:
                with self.lock:
                    self.errors[key]=str(exc) or type(exc).__name__
            finally:
                with self.lock:
                    self.working=None

    def exact_band(self,ch,lo,hi):
        # Work on one channel and retain only the requested power trace.
        energies=np.full(self.block_count,np.nan)
        with TdmsFile.open(self.path) as td:
            group,=td.groups()
            c=group.channels()[ch]
            for i in range(0,len(energies),10):
                if self.stop.is_set():
                    raise InterruptedError("已停止分析")
                count=min(10,len(energies)-i)
                raw=c.read_data(offset=i*SIZE,length=count*SIZE).reshape(count,SIZE)
                p=abs(rfft((raw-raw.mean(axis=1,keepdims=True))*TAPER,axis=1)[:,lo//10:hi//10])**2*POWER_SCALE
                energies[i:i+count]=p.sum(axis=1)
        starts=np.arange(0,len(energies),self.group)
        return np.sqrt(np.add.reduceat(energies,starts)/np.minimum(self.group,len(energies)-starts))
