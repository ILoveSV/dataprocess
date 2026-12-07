"""One entry for 400 kSa/s shape diagnostics: TDMS, time CSV or window cache."""
import argparse
import csv
from dataclasses import dataclass, field
from html import escape
import json
from pathlib import Path
import re

import numpy as np
from nptdms import TdmsFile

if __package__:
    from .shape_plots import draw_row, plt
    from .tdms_preflight import scan
else:
    from shape_plots import draw_row, plt
    from tdms_preflight import scan

FS = 400000
WINDOW = FS // 10
SCHEMA = "shape-windows-v1"


class BadPreflight(ValueError):
    def __init__(self, rows):
        super().__init__("TDMS integrity or shared time axis failed")
        self.rows = rows


class WindowStats:
    """Accumulate whole windows on the sample axis, including across read chunks."""

    def __init__(self, window=WINDOW):
        self.window = window
        self.tail = None
        self.means = []
        self.rms = []

    def push(self, x):
        x = np.asarray(x, dtype=np.float64)
        if self.tail is not None and len(self.tail):
            x = np.concatenate((self.tail, x), axis=0)
        k = len(x) // self.window
        if k:
            b = x[:k*self.window].reshape(k, self.window, *x.shape[1:])
            self.means.append(b.mean(axis=1))
            self.rms.append(b.std(axis=1))
        self.tail = x[k*self.window:].copy()

    def result(self):
        if not self.means:
            raise ValueError(f"No complete {self.window}-sample windows")
        return np.concatenate(self.means), np.concatenate(self.rms)


@dataclass
class Windows:
    mean_mv: np.ndarray
    rms_mv: np.ndarray
    duration_s: float
    channels: list[str]
    sources: list[str]
    qc_status: str
    qc: list[dict] = field(default_factory=list)

    def validate(self):
        windows = round(self.duration_s * FS) // WINDOW
        shape = (windows, len(self.channels))
        if (windows < 2 or not self.channels or self.mean_mv.shape != shape
                or self.rms_mv.shape != shape
                or not np.isfinite(self.mean_mv).all() or not np.isfinite(self.rms_mv).all()
                or np.any(self.rms_mv < 0)):
            raise ValueError(f"Invalid window data; expected at least two windows of shape {shape}")
        return self


def read_tdms(path):
    """Read raw samples once for both preflight and per-window statistics."""
    with TdmsFile.open(path) as td:
        group, = td.groups()
        channels = group.channels()
        if not channels or any(not np.isclose(c.properties.get("wf_increment",0)*FS,1,
                                             rtol=1e-9,atol=0)
                               or c.properties.get("unit_string","").lower() != "volts"
                               for c in channels):
            raise ValueError("Expected 400 kSa/s TDMS voltage channels")
        names = [c.properties.get("NI_ChannelName", c.name) for c in channels]
        n = len(channels[0])
        accum = {c.path: WindowStats() for c in channels}
    quality = list(scan(path, on_chunk=lambda key,x: accum[key].push(x)))
    if not quality or any(not r["integrity_ok"] or not r["time_compatible"] for r in quality):
        raise BadPreflight(quality)
    mean, rms = zip(*(item.result() for item in accum.values()))
    return Windows(np.column_stack(mean)*1000,np.column_stack(rms)*1000,n/FS,names,
                   [str(path)],"checked_raw",quality).validate()


def read_csv(path, *, quality=None, sources=None, sample_limit=None, columns=None):
    from pyarrow import csv as arrow_csv

    with path.open(encoding="utf-8-sig",newline="") as f:
        fields=next(csv.reader(f),[])
    channels=fields[1:]
    if fields != ["time",*[f"channel{i}" for i in range(1,len(channels)+1)]] or not channels:
        raise ValueError("Expected legacy time CSV: time,channel1,channel2,...")
    if columns is not None:
        if not set(columns).issubset(channels):
            raise ValueError("Requested channels are not in the CSV")
        channels=list(columns)
    selected=["time",*channels]
    reader=arrow_csv.open_csv(path,read_options=arrow_csv.ReadOptions(block_size=8*1024**2),
                             convert_options=arrow_csv.ConvertOptions(include_columns=selected))
    n=0
    acc=WindowStats()
    for batch in reader:
        take=batch.num_rows if sample_limit is None else min(batch.num_rows,sample_limit-n)
        t=batch.column(0).to_numpy()[:take]
        expected=np.round(np.arange(n,n+len(t),dtype=float)/FS,9)
        if not np.array_equal(t,expected):
            raise ValueError("CSV is not a continuous 400 kSa/s relative time series")
        x=np.column_stack([v.to_numpy()[:take] for v in batch.columns[1:]])
        if not np.isfinite(x).all():
            raise ValueError("CSV contains nonfinite voltage samples")
        acc.push(x)
        n+=len(t)
        if n==sample_limit:
            break
    if sample_limit is not None and n!=sample_limit:
        raise ValueError("CSV ends before the requested interval")
    m,r=acc.result()
    return Windows(m*1000,r*1000,n/FS,channels,sources or [str(path)],
                   "checked_raw_before_export" if quality else "csv_only_raw_qc_not_verified",
                   quality or []).validate()


def read_cache(path, kind=None, duration=None):
    if kind is None:
        with np.load(path,allow_pickle=False) as z:
            if str(z["schema"]) != SCHEMA:
                raise ValueError("Unknown cache version; use --cache-kind for a legacy cache")
            meta=json.loads(str(z["metadata"]))
            qc_status=meta["qc_status"].removeprefix("cache_reuse:")
            return Windows(z["mean_mv"],z["rms_mv"],meta["duration_s"],meta["channels"],
                           meta["sources"],f"cache_reuse:{qc_status}",
                           meta["qc"]).validate()
    with np.load(path,allow_pickle=False) as z:
        if kind=="battery":
            if duration is None:
                rows=json.loads((path.parent.parent/"inventory.json").read_text("utf-8"))
                row, = [r for r in rows if r["tag"]==path.stem]
                duration=row["duration_s"]
                sources=[row["source"]]
            else:
                sources=[str(path)]
            m,r=z["dc"],np.hypot(z["rms"].astype(float),z["slow"].astype(float))
            channels=[f"CH{i+1}" for i in range(m.shape[1])]
        elif kind=="tank":
            duration=float(z["duration"])
            mu=z["means"].astype(float).reshape(-1,100,len(z["channels"]))
            sigma=z["rms"].astype(float).reshape(mu.shape)
            m,r=mu.mean(axis=1),np.sqrt(np.mean(sigma**2,axis=1)+mu.var(axis=1))
            channels=list(z["channels"])
            sources=[str(path)]
        elif kind=="archive":
            if not (path.parent/"COMPLETE").is_file():
                raise ValueError("Archive is not marked complete")
            meta=json.loads((path.parent/"metadata.json").read_text("utf-8"))
            if not np.isclose(float(z["envelope_rate_hz"]),10):
                raise ValueError("Archive does not contain 0.1 s windows")
            m,r=z["slow_mean_boxcar"],z["broadband_rms"]
            duration=meta["duration_s"]
            channels=meta["channel_names"]
            sources=[meta["source_path"]]
        else:
            raise ValueError(f"Unsupported cache kind: {kind}")
    return Windows(m.astype(float)*1000,r.astype(float)*1000,duration,channels,sources,
                   "legacy_cache_raw_qc_not_verified").validate()


def save_cache(out,data):
    meta=dict(duration_s=data.duration_s,channels=data.channels,sources=data.sources,
              qc_status=data.qc_status,qc=data.qc)
    np.savez_compressed(out,schema=SCHEMA,mean_mv=data.mean_mv,rms_mv=data.rms_mv,
                        metadata=json.dumps(meta,ensure_ascii=False))


def render(out,key,label,data,channels=None):
    selected=channels or list(range(1,len(data.channels)+1))
    if len(set(selected))!=len(selected) or not all(1<=i<=len(data.channels) for i in selected):
        raise ValueError("Channel numbers must be unique and present in the input")
    pages=[]
    for first in range(0,len(selected),4):
        indices=selected[first:first+4]
        fig,axes=plt.subplots(len(indices),6,figsize=(19,1.4+2.3*len(indices)),
                              squeeze=False,layout="constrained")
        try:
            for row,i in zip(axes,indices):
                draw_row(row,data.mean_mv[:,i-1],data.rms_mv[:,i-1],f"CH{i}",
                         "#147883",report=False)
                row[0].set_xlim(0,data.duration_s)
                row[5].set_xlim(0,data.duration_s)
            span=", ".join(f"CH{i}" for i in indices)
            fig.suptitle(f"{label} | {span}",fontsize=14)
            fig.supxlabel(f"{data.duration_s:.3f} s · {len(data.mean_mv)} 个完整 0.1 s 窗；各面板自动缩放，不省略极端点。",fontsize=9)
            name=f"{key}_page{first//4+1}.png"
            fig.savefig(out/name,dpi=125)
            pages.append((span,name))
        finally:
            plt.close(fig)
    return pages


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path,help="TDMS file or directory, time CSV, or NPZ cache")
    parser.add_argument("--out",type=Path,required=True,help="new output directory")
    parser.add_argument("--channels",type=int,nargs="+",help="1-based channel numbers to plot; default: all")
    parser.add_argument("--merge-volumes",action="store_true",help="merge one continuous TDMS folder to one whole CSV")
    parser.add_argument("--cache-kind",choices=("battery","tank","archive"))
    parser.add_argument("--duration",type=float,help="optional recorded duration in seconds for battery cache")
    args=parser.parse_args(argv)
    path=args.input.resolve(strict=True)
    if args.merge_volumes and not path.is_dir():
        parser.error("--merge-volumes requires a TDMS directory")
    if args.cache_kind and path.suffix.lower()!=".npz":
        parser.error("--cache-kind applies to NPZ files")
    if args.duration is not None and args.cache_kind!="battery":
        parser.error("--duration applies only to legacy battery caches")
    files=[path] if args.merge_volumes or not path.is_dir() else sorted(path.rglob("*.tdms"))
    if not files:
        parser.error("No TDMS files found")
    out=args.out.resolve()
    if out.exists():
        parser.error("Output directory already exists; choose a new directory")
    out.mkdir(parents=True)
    records=[]
    for i,p in enumerate(files,1):
        key=f"{i:03d}_{re.sub(r'[^a-zA-Z0-9_-]+','_',p.stem)}"
        record={"input":str(p)}
        try:
            if args.merge_volumes:
                if __package__:
                    from .plot_early_tc_shape_pair import contiguous_volumes, export
                else:
                    from plot_early_tc_shape_pair import contiguous_volumes, export

                info,_=contiguous_volumes(p)
                merged=out/"merged_full.csv"
                quality=[]
                try:
                    export(info,merged,quality=quality)
                except AssertionError:
                    if quality and any(not r["integrity_ok"] or not r["time_compatible"] for r in quality):
                        raise BadPreflight(quality) from None
                    raise
                data=read_csv(merged,quality=quality,sources=[str(f) for f,_ in info])
            elif p.suffix.lower()==".tdms":
                data=read_tdms(p)
            elif p.suffix.lower()==".csv":
                data=read_csv(p)
            elif p.suffix.lower()==".npz":
                data=read_cache(p,args.cache_kind,args.duration)
            else:
                raise ValueError("Expected TDMS, time CSV or NPZ")
            record.update(duration_s=data.duration_s,windows=len(data.mean_mv),
                          channels=data.channels,sources=data.sources,
                          qc_status=data.qc_status,qc=data.qc)
            save_cache(out/f"{key}.npz",data)
            record["plots"]=render(out,key,p.name,data,args.channels)
            print(f"{p.name}: {len(data.mean_mv)} windows, {len(record['plots'])} pages",flush=True)
        except (AssertionError, KeyError, OSError, ValueError, RuntimeError, EOFError) as e:
            record["error"]=str(e) or type(e).__name__
            if isinstance(e,BadPreflight):
                record.update(qc_status="raw_preflight_failed",qc=e.rows)
            print(f"ERROR {p.name}: {record['error']}",flush=True)
        records.append(record)
    (out/"report.json").write_text(json.dumps(records,indent=2,ensure_ascii=False),encoding="utf-8")
    rows=[]
    for r in records:
        links=" · ".join(f'<a href="{name}">{span}</a>' for span,name in r.get("plots",[]))
        rows.append(f'<li>{escape(Path(r["input"]).name)} · {links or escape(r.get("error",""))}</li>')
    (out/"index.html").write_text("<!doctype html><html lang='zh-CN'><meta charset='utf-8'>"
                                  "<title>数据形态六图</title><h1>数据形态六图</h1><ul>"
                                  +"".join(rows)+"</ul></html>",encoding="utf-8")
    return int(any("error" in r for r in records))


if __name__=="__main__":
    raise SystemExit(main())
