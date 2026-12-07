"""Inventory and collect raw-rate shape plus full-coverage spectral blocks."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd
from scipy import fft, signal

from background_maw import CHASSIS
from pump_nov_background_repeatability import jobs as pump_jobs
from shape_preprocess import FS, WINDOW
from tdms_preflight import scan

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT/"experiments"
OUT = ROOT/"analysis/background_period_inventory"
CACHE = OUT/"cache"
NFFT = FS//5
WIN = signal.windows.hann(NFFT,sym=False)


def inventory():
    r=pd.read_csv(EXP/"lab_metadata/local_inventory_20261123/records.csv",low_memory=False)
    s=r[r.record_kind.eq("tdms_acquisition") & r.condition.isin(["BG","STOP","BLANK_LABEL","EMPTY_TANK_LABEL"])]
    for folder,g in s.groupby("group_path",sort=True):
        if g.batch.iloc[0]=="26.5.12":
            g=g.sort_values("volume_number_label")
            t=pd.to_datetime(g.wf_start_time_raw).astype("int64").to_numpy()/1e9
            if not np.allclose(np.diff(t),g.duration_s.iloc[:-1],atol=1e-6,rtol=0):
                raise ValueError(f"Noncontiguous split run: {folder}")
            yield dict(key=f"merged_{g.iloc[0].filename[:14]}",paths=g.path.tolist(), detector="TC2",
                       family="pump",label=g.condition.iloc[0],day="2026-05-12",seconds=g.duration_s.sum(),
                       group=folder,stop_prefix=False,trim_source="continuous_volumes")
            continue
        for x in g.itertuples(index=False):
            yield dict(key=x.filename[:14],paths=[x.path],detector=x.detector,family=x.family,
                       label=x.condition,day=x.filename_datetime_naive[:10],seconds=x.duration_s,
                       group=folder,stop_prefix=False,trim_source="labelled_background")
    for day,dist,role,p in pump_jobs():
        if role=="dedicated_stop":
            continue
        m=json.loads((p/"metadata.json").read_text("utf-8"))
        path=Path(m["source"])
        yield dict(key=path.name[:14]+"_stop10",paths=[str(path)],detector="TC2",family="pump",
                   label="STOP_PREFIX",day="2026-"+day.replace(".","-"),seconds=10.,
                   group=str(path.parent),stop_prefix=True,trim_source="operator_plan")


class Accumulator:
    def __init__(self,limit):
        self.left=limit
        self.count=0
        self.tail=np.empty(0)
        self.dc=[]
        self.rms=[]
        self.spectrum=np.zeros((4,NFFT//2+1))
        self.n=np.zeros(4,dtype=int)
        self.examples=[]
        self.example_block = min(max(0,limit//NFFT-1),max(0,limit//NFFT//2))

    def push(self,x):
        take=min(self.left,len(x))
        if not take:
            return
        self.left-=take
        x=np.concatenate((self.tail,x[:take]))
        k=len(x)//NFFT
        self.tail=x[k*NFFT:].copy()
        if k:
            b=x[:k*NFFT].reshape(k,NFFT)
            if self.count<=self.example_block<self.count+k:
                self.examples.append(b[self.example_block-self.count,:4000].astype("float32"))
            w=b.reshape(2*k,WINDOW)
            self.dc.append(w.mean(1))
            self.rms.append(w.std(1))
            v=np.abs(fft.rfft((b-b.mean(1,keepdims=True))*WIN,axis=1))**2
            phase=np.minimum(3, 4*np.arange(self.count,self.count+k)//max(1,(self.count*NFFT+len(x)+self.left)//NFFT))
            for i in np.unique(phase):
                use=phase==i
                self.spectrum[i]+=v[use].sum(0)
                self.n[i]+=use.sum()
            self.count+=k

    def finish(self):
        if self.left or not self.count:
            raise ValueError("No complete spectral blocks or truncated source")
        if len(self.tail)>=WINDOW:
            self.dc.append(np.array([self.tail[:WINDOW].mean()]))
            self.rms.append(np.array([self.tail[:WINDOW].std()]))
        return (np.concatenate(self.dc),np.concatenate(self.rms),
                self.spectrum/np.maximum(self.n[:,None],1),self.n,self.examples[0])


def collect(rec):
    target=CACHE/f'{rec["key"]}.npz'
    if target.exists():
        return
    paths=list(map(Path,rec["paths"]))
    expected=[f'cDAQ9188-{CHASSIS[rec["detector"]]}Mod{m}/ai{i}' for m in (1,2,3) for i in range(4)]
    acc={}
    from nptdms import TdmsFile
    for path in paths:
        with TdmsFile.open(path) as td:
            g,=td.groups()
            ch=g.channels()
            if [x.properties.get("NI_ChannelName",x.name) for x in ch]!=expected or any(
                    not np.isclose(x.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0) for x in ch):
                raise ValueError(f"Unexpected channels: {path}")
            if not acc:
                acc={x.path:Accumulator(round(rec["seconds"]*FS)) for x in ch}
        q=list(scan(path,on_chunk=lambda key,x:acc[key].push(x)))
        if len(q)!=12 or any(not row["integrity_ok"] or not row["time_compatible"] for row in q):
            raise ValueError(f"Failed preflight: {path}")
    m,r,p,n,e=zip(*(a.finish() for a in acc.values()))
    np.savez(target,mean=np.column_stack(m),rms=np.column_stack(r),
             power=np.stack(p,axis=1).astype("float32"),counts=np.asarray(n)[0],example=np.column_stack(e))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=2)
    args=parser.parse_args()
    CACHE.mkdir(parents=True,exist_ok=True)
    jobs=list(inventory())
    if len({r["key"] for r in jobs})!=len(jobs):
        raise ValueError("Duplicate acquisition keys")
    (OUT/"inventory.json").write_text(json.dumps(jobs,ensure_ascii=False,indent=2),encoding="utf-8")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for i,result in enumerate(pool.map(collect,jobs),1):
            if i%10==0 or i==len(jobs):
                print(f"{i}/{len(jobs)}",flush=True)


if __name__=="__main__":
    main()
