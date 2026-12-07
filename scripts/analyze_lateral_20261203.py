"""Stream the December 3 lateral scan at native sample rate."""
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.fft import rfft

from tdms_preflight import scan

FS=400_000
N=FS//10
WIN=np.hanning(N)
ROOT=Path("E:/水下信号探测/海试样件/5楼测试/12.3")
OUT=Path(__file__).resolve().parents[1]/"analysis/lateral_20261203"


def extract(path,device="TC2"):
    state={}
    with TdmsFile.open(path) as td:
        g,=td.groups()
        cs=g.channels()
        assert len(cs)==12
        for i,c in enumerate(cs):
            name=c.properties["NI_ChannelName"]
            chassis={"TC2":"1B5105D","TC1":"1855C19"}[device]
            assert name==f"cDAQ9188-{chassis}Mod{i//4+1}/ai{i%4}",name
            assert np.isclose(c.properties["wf_increment"]*FS,1)
            base=np.median(c[:FS])
            state[c.path]=[i+1,base,np.empty(0),[]]

    def append(key,x):
        _,base,tail,rows=state[key]
        x=np.concatenate((tail,x))
        n=len(x)//N*N
        state[key][2]=x[n:].copy()
        if not n:
            return
        b=x[:n].reshape(-1,N)
        dc=b.mean(axis=1)
        delta=b-base
        power=np.abs(rfft((b-dc[:,None])*WIN,axis=1))**2*2/(N*np.dot(WIN,WIN))
        rows.append(np.column_stack((dc,b.std(axis=1),
                                     delta.min(axis=1),delta.max(axis=1),
                                     np.mean(delta<-.5,axis=1),np.mean(delta>.5,axis=1),
                                     np.sqrt(power[:,4220:4227].sum(axis=1)),
                                     np.sqrt(power[:,4190:4210].sum(axis=1)),
                                     np.sqrt(power[:,4240:4260].sum(axis=1)),
                                     np.sqrt(power[:,1:100].sum(axis=1)),
                                     np.sqrt(power[:,100:2000].sum(axis=1)),
                                     np.sqrt(power[:,2000:8000].sum(axis=1)),
                                     np.sqrt(power[:,8000:20000].sum(axis=1)))))
    qc=list(scan(path,on_chunk=append))
    assert all(r["integrity_ok"] and r["time_compatible"] for r in qc),path
    cols="dc rms minimum maximum neg_occ pos_occ line neighbor_lo neighbor_hi low band1 band2 band3".split()
    ans=[]
    for i,base,_,rows in state.values():
        d=pd.DataFrame(np.concatenate(rows),columns=cols)
        d["t"]=(d.index+.5)/10
        d["ch"]=i
        d["baseline"]=base
        ans.append(d)
    result=pd.concat(ans,ignore_index=True)
    result["file"]=path.stem
    result["loc"]=path.parent.name
    return result,qc


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    res,qc=[],[]
    for p in sorted(ROOT.rglob("*.tdms")):
        d,q=extract(p)
        res.append(d)
        qc.extend(q)
        print(p.parent.name,p.stem,round(d.t.max(),1),flush=True)
    pd.concat(res,ignore_index=True).to_csv(OUT/"windows.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(qc).to_csv(OUT/"quality.csv",index=False,encoding="utf-8-sig")


if __name__=="__main__":
    main()
