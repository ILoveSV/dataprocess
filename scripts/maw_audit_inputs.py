"""Collect voltage-window statistics and evidence labels for the M/A/W audit."""
import concurrent.futures
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile

from background_maw import CHASSIS
from shape_preprocess import FS, WINDOW, read_tdms

ROOT = Path(__file__).resolve().parents[1]
AN = ROOT / "analysis"
OUT = AN / "maw_systematic_20261202"
PUMP = AN / "pump_expanded_20261130"
ORD = [0, 1, 2, 3, 4, 5, 6, 8, 9, 11]
FLOORS = np.array([50e-6, 0.001, 0.02])


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def maw(m, r):
    m, r = np.asarray(m, dtype=float), np.asarray(r, dtype=float)
    if m.shape != r.shape or len(m) < 2:
        raise ValueError("M/A/W requires at least two equal contiguous windows")
    return np.stack([m.mean(0), np.sqrt((r**2).mean(0) + m.var(0)),
                     r.std(0, ddof=1)], axis=-1)


def log_features(f):
    return np.concatenate([f[..., :1], np.log(np.maximum(f[..., 1:], 1e-12))], axis=-1)


def save_windows(out, items, m, r, slots, eligible, **row):
    if m.ndim != 2 or m.shape != r.shape or m.shape[1] != 12:
        raise ValueError((row, m.shape, r.shape))
    mark = np.full(len(m), -1, dtype=np.int8)
    for lo, hi, y in slots:
        k = np.arange(len(m))
        mark[(k >= round(lo*10)) & (k+1 <= round(hi*10))] = y
    np.savez_compressed(out / (row["id"]+".npz"), m=m, r=r, truth=mark, ok=eligible)
    items.append(dict(**row, seconds=len(m)/10, background_s=(mark == 0).sum()/10,
                      active_s=(mark == 1).sum()/10, timing=str(slots)))


def health(q, m, r):
    good = np.asarray([not (v.get("automatic_bad") or v.get("automatic_suspect")
                            or (v.get("longest_equal_points") or 0) >= 400)
                       for v in q], dtype=bool) if len(q) == 12 else np.ones(12, dtype=bool)
    # Do not reject real short excursions or synchronous rail hits using amplitude.
    return good & np.isfinite(m).all(axis=0) & np.isfinite(r).all(axis=0) & (np.median(r, axis=0) > 1e-6)


def windows_corpus():
    out = OUT / "voltage_windows"
    out.mkdir(parents=True, exist_ok=True)
    items, skipped = [], []
    seen = set()
    mask_path = AN/"background_reliability/per_record.csv"
    masks = pd.read_csv(mask_path).query("metric=='M'")
    masks = {Path(p).name[:14]: g.set_index("channel").eligible.reindex(range(1, 13)).fillna(False).to_numpy()
             for p,g in masks.groupby("path")}
    for root, descriptor in [(AN/"sea_angle_20261130", "sea30"), (AN/"battery_haishi_20261125", "sea25"),
                             (AN/"battery_20261120", "battery20")]:
        if descriptor == "sea30":
            inv = pd.read_csv(root/"inventory_qc.csv", keep_default_na=False).to_dict("records")
        else:
            inv = read_json(root/"inventory.json")
        for x in inv:
            tag = x["tag"]
            p = root/"cache"/f"{tag}.npz"
            if not p.exists() or x.get("error"):
                skipped.append(dict(source=str(p),reason="missing_or_invalid_cache"))
                continue
            source = x.get("source", x.get("path"))
            q = []
            with np.load(p) as z:
                m, r = z["dc"].astype(float), z["rms"].astype(float)
                if descriptor == "sea30":
                    m, r = m/1000, r/1000
                    q = json.loads(str(z["qc"]))
                elif descriptor == "battery20":
                    r = np.hypot(r, z["slow"].astype(float))
            match = p.with_suffix(".json")
            if descriptor == "sea25" and match.exists():
                q = [dict(longest_equal_points=v) for v in read_json(match).get("longest_equal_points", [])]
            device = x.get("device", "TC2")
            blank = x.get("blank", x.get("background", x.get("group","").startswith("403背景")))
            group = str(Path(source).parent)
            slots, evidence = [], "experiment_file_label"
            if blank:
                slots = [(0,len(m)/10,0)]
            elif descriptor == "battery20":
                ref = pd.read_csv(root/"reference_search/ch06_raw_predictions.csv",dtype={"tag": str})
                for e in ref[(ref.tag==tag)&(ref.state=="active")&ref.label.isin([-1,1])].itertuples():
                    slots.append((e.time_s-.1,e.available_s,int(e.label>0)))
                evidence = "CH8_proxy"
            else:
                slots = [(1,2.8,0),(5.5,7.7,1),(10.5,12.3,0)]
                evidence = "nominal_not_synced"
            key = Path(source).name[:14]
            if key in seen:
                raise ValueError("Duplicate acquisition: "+source)
            seen.add(key)
            elig = health(q,m,r)
            if key in masks:
                elig &= masks[key]
            save_windows(out,items,m,r,slots,elig,id=key,device=device,day=key[:8],
                         family=descriptor,group=group,blank=bool(blank),scope="full",
                         evidence=evidence,source=source,cache=str(p),bg_role="independent_blank" if blank else "mixed")

    for x in read_json(AN/"background_period_inventory/analyzed_sources.json"):
        key = x["key"]
        p = AN/"background_period_inventory/cache"/f"{key}.npz"
        source = x["paths"][0]
        if Path(source).name[:14] in seen:
            continue
        if not p.exists():
            skipped.append(dict(source=source,reason="missing_period_cache"))
            continue
        with np.load(p) as z:
            m, r = z["mean"].astype(float), z["rms"].astype(float)
        elig = health([],m,r)
        if Path(source).name[:14] in masks:
            elig &= masks[Path(source).name[:14]]
        label = x["label"]
        role = {"STOP":"powered_stop","STOP_PREFIX":"stop_prefix","EMPTY_TANK_LABEL":"empty_tank",
                "BG":"labelled_BG","BLANK_LABEL":"labelled_blank"}.get(label,label)
        save_windows(out,items,m,r,[(0,len(m)/10,0)],elig,id=key,device=x["detector"],
                     day=x["day"].replace("-",""),family=x["family"],group=x["group"],blank=True,
                     scope=x["trim_source"],evidence=label,source=source,cache=str(p),bg_role=role)
        seen.add(Path(source).name[:14])

    root=AN/"tank_narrowband_20261125"
    for x in pd.read_csv(root/"split_manifest.csv").itertuples():
        key=x.file[:14]
        if key in seen:
            continue
        p=root/"cache"/Path(x.file).with_suffix(".npz").name
        if not p.exists():
            skipped.append(dict(source=x.source,reason="missing_tank_cache"))
            continue
        with np.load(p) as z:
            m,r=z["mean"],np.sqrt(z["variance"])
        blank=x.medium=="control"
        if blank:
            slots=[(0,len(m)/10,0)]
        elif x.kv in (5,10):
            slots=[(1,3,0),(6,10,1)]
        else:
            slots=[]
        elig=health([],m,r)
        elig &= np.isin(np.arange(1,13),list(map(int,x.channels.split(";"))))
        save_windows(out,items,m,r,slots,elig,id=key,device=x.detector,day=key[:8],
                     family="tank_"+x.medium,group=x.group,blank=blank,scope="full",
                     evidence="control_or_nominal_not_synced",source=x.source,cache=str(p),
                     bg_role="tank_control" if blank else "mixed")
        seen.add(key)

    root=AN/"smu_comprehensive_20261124/haishi_multichannel"
    for x in pd.read_csv(root/"records.csv").itertuples():
        p=root/"cache"/(x.tag+".npz")
        if not p.exists() or not pd.notna(x.channels):
            skipped.append(dict(source=x.source,reason="missing_sea24_cache_or_channel_labels"))
            continue
        with np.load(p) as z:
            u,v=z["mean"],z["rms"]
        if abs(len(u)/1000-x.duration_s)>.002:
            raise ValueError((p,x.duration_s,len(u)))
        k=len(u)//100
        a,b=u[:k*100].reshape(k,100,12),v[:k*100].reshape(k,100,12)
        m,r=a.mean(1),np.sqrt((b**2).mean(1)+a.var(1))
        blank="背景" in x.condition
        slots=[(0,k/10,0)] if blank else [(1,2.8,0),(5.5,7.7,1),(10.5,12.3,0)]
        elig=health([],m,r)&np.isin(np.arange(1,13),list(map(int,x.channels.split(";"))))
        save_windows(out,items,m,r,slots,elig,id=x.tag[:14],device=x.detector,day=x.tag[:8],
                     family="sea24",group=str(Path(x.source).parent),blank=blank,scope="full",
                     evidence="file_or_nominal_not_synced",source=x.source,cache=str(p),
                     bg_role="independent_blank" if blank else "mixed")
        seen.add(x.tag[:14])

    for day in ("20260811","20260811_2"):
        for p in sorted((ROOT/"experiments"/day/"exact_archive").glob("*/envelopes.npz")):
            meta=read_json(p.with_name("metadata.json"))
            source=meta["source_path"]
            key=Path(source).name[:14]
            if key in seen:
                continue
            with np.load(p) as z:
                if float(z["envelope_rate_hz"])!=10:
                    raise ValueError(p)
                m,r=z["slow_mean_boxcar"],z["broadband_rms"]
            # Manual toggles/current settings alone do not give verified on/off timestamps.
            save_windows(out,items,m,r,[],health([],m,r),id=key,device="TC2",day=key[:8],
                         family="cathodic",group=day,blank=False,scope="full_archive",
                         evidence="no_synchronized_positive_label",source=source,cache=str(p),
                         bg_role="unlabelled")
            seen.add(key)

    sources=AN/"narrowband_transfer_20261124/electro/cache"
    electro=[]
    for p in sorted(sources.glob("*/spectra.npz")):
        meta=read_json(p.with_name("metadata.json"))
        with np.load(p) as z:
            m,r=z["mean"],np.sqrt(z["variance"])
        electro.append((p,meta["source"],meta["channels"],m,r,p.parent.name.startswith("back")))
    for p in [ROOT/"experiments/20261111_pump/cache/back/features.npz"]:
        meta=read_json(p.with_name("metadata.json"))
        with np.load(p) as z:
            m,r=z["slow_mean"],z["broadband_rms"]
        if len(m)!=int(meta["duration_s"])*10:
            raise ValueError(p)
        electro.append((p,meta["source"],meta["channels"],m,r,True))
    for p,source,names,m,r,blank in electro:
        key=Path(source).name[:14]
        dev,=[d for d,c in CHASSIS.items() if all(c in name.upper() for name in names)]
        save_windows(out,items,m,r,[(0,len(m)/10,0)] if blank else [],health([],m,r),
                     id=key,device=dev,day=key[:8],family="cathodic",group=str(Path(source).parent),
                     blank=blank,scope="full_archive",evidence="file_or_no_synchronized_positive_label",
                     source=source,cache=str(p),bg_role="labelled_BG" if blank else "unlabelled")

    root=AN/"seawater_tank_20261126"
    for meta in read_json(root/"inventory.json"):
        p=root/"cache"/(meta["tag"]+".npz")
        qr=read_json(p.with_suffix(".json"))["quality"]
        with np.load(p) as z:
            t=z["traces"]
        m,r=t[:,:,0],t[:,:,1]
        blank=meta["blank"]
        save_windows(out,items,m,r,[(0,len(m)/10,0)] if blank else [],health(qr,m,r),
                     id=meta["tag"],device=meta["device"],day=meta["tag"][:8],family="sea26_unsynced",
                     group=str(Path(meta["source"]).parent),blank=blank,scope="full",
                     evidence="file_or_unknown_phase_5s_cycles",source=meta["source"],cache=str(p),
                     bg_role="independent_blank" if blank else "unlabelled")

    for p in sorted(Path("D:/Lab/raw/sjq").rglob("*.tdms")):
        key=p.stem[:14]
        try:
            cache=AN/"sjq_signal_audit_20261125"/(p.stem+".npz")
            if cache.exists():
                with np.load(cache) as z:
                    m,r=z["metrics"][:,:,0],z["metrics"][:,:,1]
                meta=TdmsFile.read_metadata(p)
                names=[v.name for v in meta.groups()[0].channels()]
                q=[]
            else:
                d=read_tdms(p)
                m,r,names,q=d.mean_mv/1000,d.rms_mv/1000,d.channels,d.qc
            dev,=[d for d,c in CHASSIS.items() if all(c in name.upper() for name in names)]
            blank=p.parent.name=="背景"
            slots=[(0,len(m)/10,0)] if blank else []
            save_windows(out,items,m,r,slots,health(q,m,r),id=key,device=dev,day=key[:8],family="sjq",
                         group=str(p.parent),blank=blank,scope="full",evidence="no_synchronized_positive_label",
                         source=str(p),cache=str(cache),bg_role="independent_blank" if blank else "unlabelled")
        except (ValueError,OSError,IndexError) as exc:
            skipped.append(dict(source=str(p),reason=repr(exc)))

    index=pd.DataFrame(items)
    if index.id.duplicated().any():
        raise ValueError(index[index.id.duplicated(keep=False)][["id","source"]])
    index.to_csv(OUT/"voltage_manifest.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(skipped,columns=["source","reason"]).to_csv(OUT/"input_exclusions.csv",index=False,encoding="utf-8-sig")


def read_pump_task(task):
    x, centers, use = task
    dest = OUT/"pump_moments"/(x["id"]+".csv")
    if dest.exists():
        return x["file"], "cached"
    rows=[]
    if not use:
        return x["file"], "no_available_channel"
    try:
        with TdmsFile.open(x["path"]) as td:
            channels=td.groups()[0].channels()
            for ch in use:
                c=channels[ch-1]
                if not np.isclose(c.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0):
                    raise ValueError("wrong rate")
                for t in centers:
                    # Same central 1 s as the pre-existing clean-power analysis.
                    a=round((t-.5)*FS)
                    if a<0 or a+FS>len(c):
                        continue
                    v=np.asarray(c[a:a+FS],dtype=float).reshape(10,WINDOW)
                    if not np.isfinite(v).all() or np.any(np.ptp(v,axis=1)==0):
                        continue
                    m,r=v.mean(axis=1),v.std(axis=1)
                    M,A,W=maw(m,r)
                    rows.append((t,ch,M,A,W))
        pd.DataFrame(rows,columns=["center_s","ch","M","A","W"]).to_csv(dest,index=False)
        return x["file"], "ok"
    except (KeyError,OSError,ValueError) as exc:
        return x["file"],repr(exc)


def pump_corpus(workers):
    (OUT/"pump_moments").mkdir(parents=True,exist_ok=True)
    w=pd.read_csv(PUMP/"inventory.csv",dtype={"date":str},keep_default_na=False)
    qc=pd.read_csv(PUMP/"channel_qc.csv",keep_default_na=False)
    tasks=[]
    for x in w.to_dict("records"):
        p=PUMP/"records"/(x["id"]+".csv")
        if not p.exists():
            continue
        z=pd.read_csv(p)
        use=sorted(set(z.ch)&set(qc[(qc.id==x["id"]) & qc.reasons.eq("")].ch))
        tasks.append((x,sorted(z.center_s.unique()),use))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        status=[]
        for i,row in enumerate(pool.map(read_pump_task,tasks),1):
            status.append(row)
            if i%50==0 or i==len(tasks):
                print(f"pump {i}/{len(tasks)}",flush=True)
    pd.DataFrame(status,columns=["file","status"]).to_csv(OUT/"pump_input_status.csv",index=False)


if __name__ == "__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=["windows","pump"])
    p.add_argument("--workers",type=int,default=2)
    a=p.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    if a.stage=="windows":
        windows_corpus()
    else:
        pump_corpus(a.workers)
