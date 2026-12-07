"""Same-day M/A/W repeatability of separately grouped tank and battery blanks."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from background_maw import METRICS, indicators, prefix_windows

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"analysis/background_reliability"
CATALOG = ROOT/"experiments/lab_metadata/local_inventory_20261123/records.csv"
TANK_ROOT = Path("D:/Lab/raw/水下信号探测")


def load_jobs():
    inv = pd.read_csv(CATALOG,low_memory=False)
    lookup = pd.read_csv(ROOT/"experiments/202611_tank_e/array_records.csv")
    tank = {str(TANK_ROOT/r.path):r.channels for r in lookup.itertuples(index=False)}
    battery_records = json.loads((ROOT/"analysis/battery_20261120/inventory.json").read_text("utf-8"))
    battery = {r["source"]:r["good"] for r in battery_records}
    selected = inv[inv.record_kind.eq("tdms_acquisition") & (
        (inv.family.eq("tank_electric") & inv.condition.isin(["BLANK_LABEL","EMPTY_TANK_LABEL"])) |
        (inv.family.eq("battery_calibration") & inv.condition.eq("BG")))]
    if selected.filename.duplicated().any():
        raise ValueError("Duplicate acquisition in the selection")
    for r in selected.itertuples(index=False):
        is_tank = r.family=="tank_electric"
        subset = ("tank_blank" if r.condition=="BLANK_LABEL" else "tank_empty") if is_tank else "battery_blank"
        group = Path(r.group_path)
        yield dict(day=r.filename_datetime_naive[:10],subset=subset,group_path=r.group_path,
                   setup=group.parent.name if is_tank else group.name,detector=r.detector,
                   path=r.path,bytes=r.bytes,
                   good=[int(v) for v in (tank if is_tank else battery)[r.path].split(";")])


def measure(rec):
    path=Path(rec["path"])
    if path.stat().st_size!=rec["bytes"]:
        raise ValueError(f"Inventory byte count mismatch: {path}")
    m,r,qc=prefix_windows(path,rec["detector"])
    vals=indicators(m,r)
    rows = [dict(**{k:v for k,v in rec.items() if k!="good"},channel=i,metric=metric,
                 value_v=v,eligible=i in rec["good"],
                 quality_flag="" if i in rec["good"] else "excluded_in_prior_record_qc")
            for i,ch in enumerate(vals,1) for metric,v in zip(METRICS,ch)]
    return rows,qc


def summary(d):
    key=["subset","day","detector","setup","group_path","channel","metric"]
    rows=[]
    for policy,mask in [("primary",d.eligible),("all_channels_diagnostic",np.full(len(d),True))]:
        for group,z in d.groupby(key,sort=True):
            use = z[mask.loc[z.index]] if isinstance(mask,pd.Series) else z
            v=use.value_v.to_numpy()
            df=max(0,len(v)-1)
            rows.append(dict(**dict(zip(key,group)),policy=policy,n_total=len(z),n_valid=len(v),
                             mean_v=np.mean(v) if len(v) else np.nan,
                             s1_uv=np.std(v,ddof=1)*1e6 if df else np.nan,df_s1=df))
    return pd.DataFrame(rows)


def figures(d):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    for label,title in [("tank_blank","水桶空白"),("tank_empty","空桶"),
                        ("battery_blank","电池背景")]:
        x=d[(d.subset==label)&(d.policy=="primary")]
        blocks=list(x.groupby(["day","detector","setup"],sort=True))
        fig,axes=plt.subplots(1,3,figsize=(13,6.1),layout="constrained",sharey=True)
        labels=[f"{day[5:]} {detector} "+(
            "外侧" if day=="2026-11-09" else loc.removesuffix("-TC2"))
            for (day,detector,loc),_ in blocks]
        for ax,metric in zip(axes,METRICS):
            for i,((_,detector,_),z) in enumerate(blocks):
                v=z[z.metric==metric].s1_uv.dropna()
                c="#226884" if detector=="TC1" else "#a85736"
                ax.scatter(v,np.full(len(v),i),color=c,s=14,alpha=.46)
                if len(v):
                    ax.scatter(v.median(),i,marker="D",edgecolor="white",lw=.5,color=c,s=44)
            ax.set(title=metric,xlabel="S1 (µV)",yticks=range(len(labels)),yticklabels=labels)
            if label=="tank_blank":
                ax.set_xscale("symlog",linthresh={"M":10,"A":1,"W":.1}[metric])
                ax.set_xlim(0,2*x.loc[x.metric==metric,"s1_uv"].max())
            ax.grid(axis="x",alpha=.23)
        axes[0].invert_yaxis()
        fig.suptitle(f"{title} · 同日重复性（点：通道，菱形：通道中位数）")
        fig.savefig(OUT/f"{label}_s1.png",dpi=145)
        plt.close(fig)


def review_waveforms(d):
    # Selected after screening; these are waveform evidence, not new exclusion rules.
    cases = {"143114":(1,2),"143603":(1,2),"144118":(1,2),
             "144609":(1,2),"145107":(1,2),"145529":(1,)}
    f = d[d.metric=="A"].drop_duplicates("path").copy()
    f["tag"] = f.path.map(lambda p:Path(p).name[8:14])
    f = f[(f.day=="2026-11-10") & (f.detector=="TC2") & f.tag.isin(cases)]
    if len(f)!=len(cases):
        raise ValueError("Review cases are missing or ambiguous")
    fig,axes=plt.subplots(3,1,figsize=(10,7.6),layout="constrained")
    audit=[]
    for row in f.sort_values("tag").itertuples(index=False):
        mean,rms,_=prefix_windows(row.path,row.detector)
        t=(np.arange(len(mean))+.5)/10
        for ch in cases[row.tag]:
            j=ch-1
            audit.append(dict(path=row.path,ch=ch,min_window_mean_v=mean[:,j].min(),
                              max_window_mean_v=mean[:,j].max(),max_window_rms_v=rms[:,j].max(),
                              max_window_rms_s=t[np.argmax(rms[:,j])]))
            if row.tag=="145529":
                axes[2].plot(t,rms[:,j]*1000,label=row.tag)
            else:
                axes[j].plot(t,mean[:,j],label=row.tag,alpha=.82,lw=1)
    for ax,title,y in zip(axes,("正北空白 CH1","正北空白 CH2",
                                "东北空白 CH1 单份异常"),
                          ("窗均值 (V)","窗均值 (V)","窗内 RMS (mV)")):
        ax.set(title=title,ylabel=y,xlim=(0,10))
        ax.legend(fontsize=8,ncol=5)
    axes[-1].set_xlabel("相对采集时间 (s)")
    fig.savefig(OUT/"review_waveforms.png",dpi=145)
    plt.close(fig)
    pd.DataFrame(audit).to_csv(OUT/"review_waveforms.csv",index=False,encoding="utf-8-sig")


def main():
    OUT.mkdir(exist_ok=True)
    todo=list(load_jobs())
    expected={"tank_blank":45,"tank_empty":40,"battery_blank":2}
    found=pd.Series([r["subset"] for r in todo]).value_counts().to_dict()
    if found!=expected:
        raise ValueError(f"Unexpected group counts: {found}")
    all_rows,all_qc=[],[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i,(rows,qc) in enumerate(pool.map(measure,todo),1):
            all_rows.extend(rows)
            all_qc.extend(qc)
            if i%10==0 or i==len(todo):
                print(f"Read and checked {i}/{len(todo)}",flush=True)
    d=pd.DataFrame(all_rows)
    s=summary(d)
    k=["subset","day","detector","setup","group_path","metric"]
    primary=s[(s.policy=="primary") & (s.df_s1>0)]
    group=(primary.groupby(k).agg(valid_channels=("channel","size"),records=("n_total","max"),
            s1_median_uv=("s1_uv","median"),s1_min_uv=("s1_uv","min"),s1_max_uv=("s1_uv","max"))
           .reset_index())
    d.to_csv(OUT/"per_record.csv",index=False,float_format="%.12g",encoding="utf-8-sig")
    s.to_csv(OUT/"by_channel.csv",index=False,float_format="%.9g",encoding="utf-8-sig")
    group.to_csv(OUT/"groups.csv",index=False,float_format="%.9g",encoding="utf-8-sig")
    pd.DataFrame(all_qc).to_csv(OUT/"preflight.csv",index=False,encoding="utf-8-sig")
    figures(s)
    review_waveforms(d)


if __name__=="__main__":
    main()
