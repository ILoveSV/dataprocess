"""Read-only audit of the E-drive tank SMU and array records."""

import argparse
from pathlib import Path
import re

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft


FS = 400_000
BIN = 400


def smu_trace(path):
    data = pd.read_csv(path, encoding="utf-8-sig")
    columns = ["CH1 Current", "CH1 Time"]
    blank = data[columns].isna().all(axis=1)
    data = data.loc[~blank]
    current = pd.to_numeric(data["CH1 Current"], errors="raise").to_numpy() * 1e9
    t = pd.to_numeric(data["CH1 Time"], errors="raise").to_numpy()
    if not (np.isfinite(current).all() and np.isfinite(t).all()):
        raise ValueError("Nonfinite SMU values")
    dt = np.diff(t)
    if not (dt > 0).all() or t[-1] - t[0] < 2:
        raise ValueError("SMU time resets or short trace")
    return t,current,int(blank.sum())


def smu(path):
    t,current,blank = smu_trace(path)
    dt = np.diff(t)
    initial = current[t <= t[0] + 1]
    initial_median = np.median(initial)
    centered = current - initial_median
    lo, hi = centered.argmin(), centered.argmax()
    return dict(points=len(t), blank_export_rows=blank,
                first_s=t[0], last_s=t[-1], dt_ms=1000*np.median(dt),
                dt_max_ms=1000*dt.max(), initial_median_na=initial_median,
                initial_robust_sd_na=1.4826*np.median(abs(initial-initial_median)),
                min_na=centered[lo], min_t_s=t[lo], max_na=centered[hi], max_t_s=t[hi],
                raw_min_na=current[lo], raw_max_na=current[hi], robust_span_na=
                np.quantile(centered,.99)-np.quantile(centered,.01))


def array_features(path):
    parts, noise, means, peaks = [], [], [], []
    carry = np.empty((12, 0))
    previous = None
    seen = 0
    with TdmsFile.open(path) as f:
        g, = f.groups()
        refs = g.channels()
        if len(refs) != 12 or any(len(c) != len(refs[0]) or not np.isclose(
            c.properties["wf_increment"], 1/FS, rtol=1e-6, atol=0) for c in refs
        ) or f.file_status.incomplete_final_segment:
            raise ValueError("Unexpected channels, sample rate, count or incomplete file")
        props = refs[0].properties
        stamp = str(props["wf_start_time"])
        ni = props.get("NI_ChannelName", refs[0].name)
        for chunk in f.data_chunks():
            cc = chunk[g.name].channels()
            if not cc or not len(cc[0]):
                continue
            if any(c.offset!=seen or c.name!=r.name for c,r in zip(cc,refs)):
                raise ValueError("TDMS discontinuity")
            x = np.stack([c[:] for c in cc])
            if not np.isfinite(x).all():
                raise ValueError("Nonfinite TDMS samples")
            seen += x.shape[1]
            x = np.concatenate((carry, x), axis=1)
            nb = x.shape[1]//BIN
            carry = x[:, nb*BIN:].copy()
            if not nb:
                continue
            x = x[:, :nb*BIN]
            if previous is None:
                previous = x[:, :1]
            diff = np.diff(x, axis=1, prepend=previous)
            previous = x[:, -1:].copy()
            a = x.reshape(12, nb, BIN)
            m = a.mean(axis=2)
            parts.append(np.max(abs(diff.reshape(a.shape)),axis=2).T)
            noise.append(a.std(axis=2).T)
            means.append(m.T)
            # Max excursions relative to each local mean, not relative to zero volts.
            peaks.append(np.maximum(a.max(axis=2)-m,m-a.min(axis=2)).T)
        if seen != len(refs[0]):
            raise ValueError("Read count mismatch")
    return np.concatenate(parts), np.concatenate(noise), np.concatenate(means), np.concatenate(peaks), seen, stamp, ni


def pulse_metrics(dv, rms, mean, peak, endpoint=False):
    ref = np.r_[0:1000,len(dv)-1000:len(dv)] if endpoint else np.arange(1000)
    r0, bias = np.median(rms[ref],axis=0), np.median(mean[ref],axis=0)
    good = ((r0 > 1e-8) & (r0 < 4*np.median(r0)) & (abs(bias-np.median(bias))<.5))
    if good.sum()<3 or len(dv)<2000:
        raise ValueError("Insufficient baseline or channels")
    ratio = dv[:,good] / np.maximum(np.quantile(dv[ref][:,good],.99,axis=0),1e-12)
    score = np.partition(ratio,-3,axis=1)[:,-3]
    hits = np.flatnonzero(score[1000:]>=5)+1000
    groups = np.split(hits,np.flatnonzero(np.diff(hits)>20)+1) if len(hits) else []
    i = 1000+np.argmax(score[1000:])
    row = dict(channels=";".join(map(str,np.flatnonzero(good)+1)), baseline_rms_mv=1000*np.median(r0[good]),
               pulse_score=float(score[i]), peak_mv=float(1000*peak[i,good].max()), clusters=len(groups))
    events = [dict(t_s=(j+.5)/1000,score=score[j],n_channels=int((ratio[j]>=5).sum()),
                   peak_mv=1000*peak[j,good].max()) for g in groups for j in [g[score[g].argmax()]]]
    return row, events


def band_audit(root, output):
    """Compare 10 kV records without assuming which interior bins are energized."""
    size = FS//10
    window = np.hanning(size+1)[:-1]
    freq = fft.rfftfreq(size,1/FS)
    bands = [(20,100),(100,1000),(1000,20000),(20000,80000),(80000,199900)]
    masks = [(freq>=lo)&(freq<hi) for lo,hi in bands]
    inventory = pd.read_csv(output/"array_records.csv").drop_duplicates("filename")
    results = []
    for row in inventory.itertuples():
        group = row.group.lower()
        if not group.endswith("/10kv") or not any(x in group for x in ("信号源","加盐tc2")):
            continue
        if "/西北方/" in group or "/水桶西北方/" in group:
            continue  # TC1 comparison uses north for both media.
        mask = [int(i)-1 for i in row.channels.split(";")]
        carry = np.empty((len(mask),0))
        power = []
        with TdmsFile.open(root/row.path) as f:
            g, = f.groups()
            for chunk in f.data_chunks():
                channels = chunk[g.name].channels()
                x = np.concatenate((carry,np.stack([channels[i][:] for i in mask])),axis=1)
                count = x.shape[1]//size
                carry = x[:,count*size:].copy()
                for k in range(count):
                    a = x[:,k*size:(k+1)*size]
                    p = abs(fft.rfft((a-a.mean(1,keepdims=True))*window,axis=1,workers=2))**2
                    power.append(np.stack([p[:,m].sum(1) for m in masks],axis=1))
        powers = np.stack(power)
        reference = np.median(np.concatenate([powers[:10],powers[-10:]]),axis=0)
        middle = np.median(powers[10:-10],axis=0)
        delta = np.median(10*np.log10(np.maximum(middle,1e-30)/np.maximum(reference,1e-30)),axis=0)
        results.append(dict(path=row.path,group=row.group,**{
            f"{lo}_{hi}_db": v for (lo,hi),v in zip(bands,delta)}))
        print("Bands:",row.filename,flush=True)
    pd.DataFrame(results).to_csv(output/"bands_10kv.csv",index=False)


def summarize_smu(output):
    s = pd.read_csv(output/"smu_records.csv")
    s["negative_peak_na"] = -s.min_na
    s["negative_larger"] = -s.min_na > s.max_na
    s.groupby(["group","nominal_kv"],dropna=False).agg(
        files=("path","size"), baseline_robust_sd_na=("initial_robust_sd_na","median"),
        negative_peak_na=("negative_peak_na","median"), minimum_peak_na=("negative_peak_na","min"),
        maximum_peak_na=("negative_peak_na","max"), negative_larger_files=("negative_larger","sum"),
        earliest_min_s=("min_t_s","min"), latest_min_s=("min_t_s","max"),
    ).to_csv(output/"smu_groups.csv")


def summarize(output):
    summarize_smu(output)
    a = pd.read_csv(output/"array_records.csv")
    a["alarm"] = a.clusters > 0
    a["endpoint_alarm"] = a.endpoint_clusters > 0
    a.groupby("group").agg(
        files=("path","size"), alarms=("alarm","sum"), endpoint_alarms=("endpoint_alarm","sum"),
        clusters=("clusters","sum"), median_baseline_rms_mv=("baseline_rms_mv","median"),
        max_score=("pulse_score","max"), max_peak_mv=("peak_mv","max"),
    ).to_csv(output/"array_groups.csv")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("root",type=Path)
    args.add_argument("output",type=Path)
    args.add_argument("--smu-only",action="store_true")
    args.add_argument("--array-only",action="store_true")
    args.add_argument("--bands-only",action="store_true")
    args.add_argument("--summarize-only",action="store_true")
    a = args.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    if a.summarize_only:
        summarize(a.output)
        return
    if a.bands_only:
        band_audit(a.root,a.output)
        return
    smu_rows, errors = [], []
    for f in sorted(a.root.rglob("*.csv")) if not a.array_only else ():
        path = f.relative_to(a.root)
        kv = re.search(r"(\d+)\s*kv",f.name,re.I) or re.fullmatch(r"(\d+)\s*kv",f.parent.name,re.I)
        key = dict(path=path.as_posix(), group=path.parent.as_posix(),
                   nominal_kv=int(kv[1]) if kv else None, filesystem_mtime=f.stat().st_mtime)
        try:
            smu_rows.append(key|smu(f))
        except (ValueError, KeyError, OSError) as e:
            errors.append(key|dict(error=str(e)))
    if not a.array_only:
        pd.DataFrame(smu_rows).to_csv(a.output/"smu_records.csv",index=False)
        pd.DataFrame(errors,columns=["path","error"]).to_csv(a.output/"smu_errors.csv",index=False)
        print("SMU",len(smu_rows),"errors",len(errors),flush=True)
    if a.smu_only:
        summarize_smu(a.output)
        return
    rows, events = [], []
    errors = []
    files = sorted(a.root.rglob("*.tdms"), key=lambda f: (
        not any(s in str(f) for s in ("信号源","加盐TC2")),str(f)))
    for no, f in enumerate(files,1):
        path = f.relative_to(a.root)
        key = dict(path=path.as_posix(), group=path.parent.as_posix(), filename=f.name,
                   bytes=f.stat().st_size)
        try:
            dv,rms,mean,peak,n,t,ni = array_features(f)
            first, found = pulse_metrics(dv,rms,mean,peak)
            endpoints,_ = pulse_metrics(dv,rms,mean,peak,endpoint=True)
            rows.append(key|first|dict(samples=n,duration_s=n/FS,wf_start_time=t,ni_first=ni,
                        endpoint_score=endpoints["pulse_score"],endpoint_clusters=endpoints["clusters"]))
            events.extend(key|event for event in found)
        except (ValueError, RuntimeError, AssertionError, OSError, EOFError) as e:
            errors.append(key|dict(error=str(e)))
        if no%5==0 or no==len(files):
            pd.DataFrame(rows).to_csv(a.output/"array_records.csv",index=False)
            pd.DataFrame(events).to_csv(a.output/"array_events.csv",index=False)
            pd.DataFrame(errors,columns=["path","error"]).to_csv(a.output/"read_errors.csv",index=False)
            print("TDMS",no,len(files),"errors",len(errors),flush=True)


if __name__=="__main__":
    main()
