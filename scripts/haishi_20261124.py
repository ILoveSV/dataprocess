"""New sea-trial specimen: reuse TDMS checks, exact moments and pulse rule."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft

from analyze_202611_tank_e import pulse_metrics
from shape_preprocess import WindowStats
from tdms_preflight import scan
from shape_plots import draw_row, plt

BASE=Path(__file__).resolve().parents[1]
ROOT=Path("E:/水下信号探测/海试样件")
OUT=BASE/"analysis/smu_comprehensive_20261124/haishi_multichannel"
FS=400000
BANDS=((20,100),(100,1000),(1000,20000),(20000,80000),(80000,199900))


class Accumulator:
    def __init__(self):
        self.ms=WindowStats(400)
        self.tail=np.empty(0)
        self.last=None
        self.dv=[]
        self.peak=[]
        self.fft_tail=np.empty(0)
        self.bands=[]
        self.psd_sum=np.zeros(20001)
        self.spectral_windows=0

    def push(self,x):
        self.ms.push(x)
        a=np.r_[self.tail,x]
        n=len(a)//400
        self.tail=a[n*400:].copy()
        if n:
            a=a[:n*400]
            d=np.diff(a,prepend=a[0] if self.last is None else self.last)
            self.last=a[-1]
            a=a.reshape(n,400)
            self.dv.append(np.max(abs(d.reshape(n,400)),axis=1))
            self.peak.append(np.max(abs(a-a.mean(axis=1,keepdims=True)),axis=1))
        z=np.r_[self.fft_tail,x]
        n=len(z)//40000
        self.fft_tail=z[n*40000:].copy()
        if n:
            z=z[:n*40000].reshape(n,40000)
            w=np.hanning(40001)[:-1]
            p=abs(fft.rfft((z-z.mean(axis=1,keepdims=True))*w,axis=1))**2/(FS*np.sum(w*w))
            p[:,1:-1]*=2
            self.psd_sum+=p.sum(axis=0)
            self.spectral_windows+=n
            freq=fft.rfftfreq(40000,1/FS)
            self.bands.append(np.column_stack([p[:,(freq>=lo)&(freq<hi)].sum(axis=1)*10 for lo,hi in BANDS]))


def extract(path):
    with TdmsFile.open(path) as f:
        g,=f.groups(); channels=g.channels()
        if len(channels)!=12 or any(not np.isclose(c.properties["wf_increment"]*FS,1) for c in channels):
            raise ValueError(f"Unexpected channels/rate: {path}")
        names=[c.properties.get("NI_ChannelName",c.name) for c in channels]
        sample_count=len(channels[0]); start=str(channels[0].properties["wf_start_time"])
        acc={c.path:Accumulator() for c in channels}
    quality=list(scan(path,on_chunk=lambda key,x:acc[key].push(x)))
    if not all(q["integrity_ok"] and q["time_compatible"] for q in quality):
        raise ValueError(f"Failed preflight: {path}")
    means,rms=zip(*(a.ms.result() for a in acc.values()))
    mean,rms=np.column_stack(means),np.column_stack(rms)
    dv=np.column_stack([np.concatenate(a.dv) for a in acc.values()])
    peak=np.column_stack([np.concatenate(a.peak) for a in acc.values()])
    bands=np.stack([np.concatenate(a.bands) for a in acc.values()],axis=1)
    psd=np.column_stack([a.psd_sum/a.spectral_windows for a in acc.values()])
    result,events=pulse_metrics(dv,rms,mean,peak)
    return dict(mean=mean,rms=rms,dv=dv,peak=peak,bands=bands,psd=psd),quality,result,events,names,sample_count,start


def run():
    OUT.mkdir(parents=True,exist_ok=True); (OUT/"cache").mkdir(exist_ok=True); (OUT/"sixplots").mkdir(exist_ok=True)
    rows,qcs,events,channels=[],[],[],[]
    copies=[]
    for p in sorted(ROOT.rglob("*.tdms")):
        if not p.name.startswith("20261124"):
            old=list(Path("D:/Lab/raw/TC2-电池电源标定").rglob(p.name))
            copies.append(dict(path=str(p),name=p.name,old_source=str(old[0]) if old else "",
                               same_bytes=bool(old and old[0].stat().st_size==p.stat().st_size),
                               action="excluded_as_previously_analyzed_date; no independent repeat claimed"))
            continue
        rel=p.relative_to(ROOT).as_posix()
        tag=p.stem
        target=OUT/"cache"/(tag+".npz")
        meta_path=OUT/"cache"/(tag+".json")
        if target.exists() and meta_path.exists():
            meta=json.loads(meta_path.read_text(encoding="utf-8"))
            if meta["bytes"]!=p.stat().st_size or meta["mtime_ns"]!=p.stat().st_mtime_ns:
                raise ValueError("Cached source changed")
            with np.load(target) as z: data={key:z[key] for key in z.files}
        else:
            data,qc,result,ev,names,n,start=extract(p)
            meta=dict(path=rel,source=str(p),bytes=p.stat().st_size,mtime_ns=p.stat().st_mtime_ns,
                      detector="TC1" if "/TC1/" in "/"+rel else "TC2",condition=p.parent.name,
                      n=n,duration_s=n/FS,start=start,channels=names,qc=qc,result=result,events=ev)
            np.savez_compressed(target,**data)
            meta_path.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
        key={k:meta[k] for k in ("path","source","detector","condition","duration_s","start")}
        rows.append(key|dict(tag=tag)|meta["result"])
        qcs.extend(dict(tag=tag,**q) for q in meta["qc"])
        events.extend(dict(tag=tag,**e) for e in meta["events"])
        n100=len(data["mean"])//100
        m=data["mean"][:n100*100].reshape(n100,100,12).mean(axis=1)
        r=np.sqrt((data["rms"][:n100*100]**2).reshape(n100,100,12).mean(axis=1)
                  +data["mean"][:n100*100].reshape(n100,100,12).var(axis=1))
        good={int(s) for s in meta["result"]["channels"].split(";")}
        for ch in range(12):
            ref=np.median(m[:10,ch]); base=np.median(r[:10,ch])
            channels.append(key|dict(tag=tag,channel=ch+1,conventional=ch+1 in good,
                baseline_v=ref,baseline_rms_mv=1000*base,
                mean_span_mv=1000*np.ptp(m[:,ch]),max_abs_mean_change_mv=1000*np.max(abs(m[10:,ch]-ref)),
                rms_ratio_max=float(np.max(r[10:,ch])/base),
                **{f"band_{lo}_{hi}_max_db":float(np.max(10*np.log10(data["bands"][10:,ch,j]/np.median(data["bands"][:10,ch,j]))))
                   for j,(lo,hi) in enumerate(BANDS)}))
        for first in range(0,12,4):
            dest=OUT/"sixplots"/f"{tag}_ch{first+1:02d}.png"
            if dest.exists(): continue
            fig,axes=plt.subplots(4,6,figsize=(19,10),layout="constrained")
            for j,ax in enumerate(axes):
                ch=first+j
                draw_row(ax,m[:,ch]*1000,r[:,ch]*1000,f"CH{ch+1}","#147883",report=False)
            fig.suptitle(meta["detector"]+" / "+meta["condition"]+" / "+tag+" | 0.1s，全时间轴")
            fig.savefig(dest,dpi=110); plt.close(fig)
        print(tag,meta["detector"],meta["condition"],round(meta["duration_s"],2),meta["result"]["channels"],flush=True)
        pd.DataFrame(rows).to_csv(OUT/"records.csv",index=False,encoding="utf-8-sig")
        pd.DataFrame(channels).to_csv(OUT/"channels.csv",index=False,encoding="utf-8-sig")
        pd.DataFrame(qcs).to_csv(OUT/"preflight.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(events).to_csv(OUT/"pulse_events.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(copies).to_csv(OUT/"previous_date_paths.csv",index=False,encoding="utf-8-sig")
    print("NEW",len(rows),"previous-date paths",len(copies),flush=True)


if __name__=="__main__": run()
