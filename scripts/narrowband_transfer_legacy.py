"""Whole acquisition legacy pump PSD comparison, including contiguous May volumes."""
import json
import re

import numpy as np
import pandas as pd
from scipy import ndimage, signal

from narrowband_transfer_extract import ROOT,OUT,SpectrumAccumulator,FS
from plot_early_tc_shape_pair import contiguous_volumes
from tdms_preflight import scan
from nptdms import TdmsFile

DEST=OUT/"legacy"
F=np.arange(20001)*10.


def may_extract():
    raw=__import__("pathlib").Path("D:/Lab/raw/raw/26.5.12")
    for folder in sorted(raw.iterdir()):
        if not folder.is_dir():
            continue
        target=DEST/"cache"/f"20260512_{folder.name}.npz"
        if target.exists():
            continue
        volumes,count=contiguous_volumes(folder,chassis="1B5105D")
        g,=TdmsFile.read_metadata(volumes[0][0]).groups()
        acc={c.path:SpectrumAccumulator() for c in g.channels()}
        checks=[]
        for path,_ in volumes:
            qc=list(scan(path,on_chunk=lambda key,x:acc[key].push(x)))
            if not all(r["integrity_ok"] and r["time_compatible"] for r in qc):
                raise ValueError(f"Preflight failed: {path}")
            checks.extend(qc)
        a=list(acc.values())
        p=np.stack([x.spectra for x in a],axis=1)
        epochs=np.stack([v.mean(0) for v in np.array_split(p,8)])
        mean=np.column_stack([x.means for x in a]);var=np.column_stack([x.variances for x in a])
        np.savez_compressed(target,psd_mean=p.mean(0),epochs=epochs,frequency_hz=np.arange(p.shape[-1])*10.,
                            mean_v=mean.mean(0),std_v=np.sqrt(var.mean(0)+mean.var(0)),duration_s=count/FS)
        meta=dict(key=f"20260512_{folder.name}",volumes=len(volumes),samples=count,duration_s=count/FS,
                  paths=[str(p) for p,_ in volumes],preflight=checks)
        target.with_suffix(".json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
        print(f"May {folder.name}: {len(volumes)} volumes merged, {count/FS:.3f} seconds",flush=True)


def band_power(p,f):
    df=float(f[1]-f[0])
    width=round(60/df)|1
    q=ndimage.uniform_filter1d(p,size=width,axis=-1,mode="nearest")*width*df
    return np.stack([np.interp(F,f,row) for row in q])


def inventory():
    rows=[]
    for p in sorted((DEST/"cache").glob("20260512_*.npz")):
        case=p.stem.split("_",1)[1];match=re.match(r"(\d+)m(\d+)hz",case)
        distance,hz=map(int,match.groups())
        with np.load(p) as z:
            power=band_power(z["psd_mean"],z["frequency_hz"])
            mean,sd=z["mean_v"],z["std_v"]
            seconds=float(z["duration_s"])
        rows.append(dict(key=p.stem,day="20260512",detector="TC2",session=f"{distance}m",condition=f"{hz}hz" if hz else "vfd_stop",
                         power=power,mean=mean,sd=sd,duration=seconds,cache=str(p)))
    for date,root in [("20260617",ROOT/"experiments/20260617/exact_archive"),
                      ("20260731",ROOT/"experiments/20260731/tdms/exact_archive"),
                      ("20260806",ROOT/"experiments/20260806/exact_archive")]:
        manifest=None
        if date=="20260731":
            manifest=json.loads((root.parent/"analysis_manifest.json").read_text("utf-8"))["cases"]
        elif date=="20260806":
            manifest=json.loads((root.parent/"analysis_manifest.json").read_text("utf-8"))["cases"]
        for p in sorted(root.iterdir()):
            if not p.is_dir():
                continue
            meta=json.loads((p/"metadata.json").read_text("utf-8"))
            if date=="20260617":
                m=re.match(r"(\d+)m_(\d+)hz",p.name)
                dist,hz=map(int,m.groups())
                detector="TC1";session=f"{dist}m";condition=f"{hz}hz" if hz else "vfd_stop"
            else:
                info=next(r for r in manifest if r["case_id"]==p.name)
                detector=info["detector"];condition=info["condition"]
                session=info["session"] if date=="20260731" else info.get("arrangement") or "vfd"
            with np.load(p/"welch.npz") as z:
                power=band_power(z["psd_mean"],z["frequency_hz"])
            health=json.loads((p/"health.json").read_text("utf-8"))
            rows.append(dict(key=f"{date}_{p.name}",day=date,detector=detector,session=session,condition=condition,
                             power=power,mean=np.array([h["mean"] for h in health]),sd=np.array([h["std"] for h in health]),
                             duration=meta["duration_s"],cache=str(p)))
    return rows


def analyze(rows):
    out=[];pairs=[];maps=[]
    for r in rows:
        reference=[s for s in rows if s["day"]==r["day"] and s["detector"]==r["detector"] and
                   s["session"]==r["session"] and s["condition"]=="vfd_stop"]
        if r["condition"]=="vfd_stop" or not reference:
            continue
        ref,=reference
        gain=10*np.log10(np.maximum(r["power"],1e-30)/np.maximum(ref["power"],1e-30))
        healthy=(r["sd"]<4*np.median(r["sd"]))&(ref["sd"]<4*np.median(ref["sd"]))&(
            abs(r["mean"]-np.median(r["mean"]))<.5)&(abs(ref["mean"]-np.median(ref["mean"]))<.5)
        pairs.append(dict(key=r["key"],reference=ref["key"],day=r["day"],detector=r["detector"],session=r["session"],condition=r["condition"],
                          gain=gain,healthy=healthy))
        for ch in range(12):
            for frequency in (4000,8000,12000,42230):
                k=round(frequency/10)
                out.append(dict(key=r["key"],reference=ref["key"],day=r["day"],detector=r["detector"],
                                session=r["session"],condition=r["condition"],ch=ch+1,frequency_hz=frequency,
                                rms_uv=np.sqrt(r["power"][ch,k])*1e6,reference_rms_uv=np.sqrt(ref["power"][ch,k])*1e6,
                                delta_db=gain[ch,k],ordinary=bool(healthy[ch])))
    pd.DataFrame(out).to_csv(DEST/"fixed_line_contrasts.csv",index=False,encoding="utf-8-sig")
    candidates=[]
    for detector in ("TC1","TC2"):
        selected=[r for r in pairs if r["detector"]==detector and r["condition"]!="background"]
        gains=np.stack([r["gain"] for r in selected])
        mask=np.stack([r["healthy"] for r in selected])
        median=np.median(gains,axis=0)
        agreement=np.mean(np.sign(gains)==np.sign(median),axis=0)
        # Cross-acquisition persistence, not significance or independently validated discovery.
        score=abs(median)*agreement**5
        score[:,(F<40)|(F>199000)]=0
        for ch in range(12):
            peaks=signal.find_peaks(score[ch],distance=30)[0]
            for rank,k in enumerate(sorted(peaks,key=lambda k:score[ch,k],reverse=True)[:5],1):
                candidates.append(dict(detector=detector,ch=ch+1,rank=rank,frequency_hz=F[k],median_gain_db=median[ch,k],
                                       same_direction_fraction=agreement[ch,k],pairs=len(selected),healthy_pairs=int(mask[:,ch].sum()),score=score[ch,k]))
        np.savez_compressed(DEST/f"{detector}_contrast_map.npz",frequency_hz=F,median_gain_db=median,agreement=agreement)
    pd.DataFrame(candidates).to_csv(DEST/"legacy_discovery.csv",index=False,encoding="utf-8-sig")
    manifest=[{k:v for k,v in r.items() if k not in {"power","mean","sd"}} for r in rows]
    (DEST/"inventory.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Legacy: {len(rows)} acquisitions, {len(pairs)} paired contrasts",flush=True)


if __name__=="__main__":
    (DEST/"cache").mkdir(parents=True,exist_ok=True)
    may_extract()
    analyze(inventory())
