"""M/A/W on matched November pump STOP prefixes, one observation per file."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from background_maw import METRICS, SECONDS, indicators, prefix_windows

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"analysis/pump_nov_background_repeatability"
EXP = ROOT/"experiments"


def jobs():
    update = json.loads((EXP/"lab_metadata/local_inventory_20261123/operator_updates.json").read_text("utf-8"))
    confirmed = {Path(r["path"]).name:int(r["distance_m"]) for r in update["Q06_distance_confirmed"]}
    old = EXP/"20261111_pump"
    labels = json.loads((old/"record_labels.json").read_text("utf-8"))
    for row in labels["records"]:
        distance = confirmed.get(Path(row["source"]).name,row["distance_m"])
        if distance is None:
            continue
        initial = labels["protocols"][row["mode"]][0]
        if initial["state"]!="STOP" or initial["t_end_s"]<=SECONDS:
            raise ValueError("Insufficient initial STOP interval")
        yield "11.11",distance,"scheduled_stop_prefix",old/"cache"/row["case"]
    new = EXP/"20261112_pump"
    starts = {2:15,3:25,4:15}
    for d,t in starts.items():
        if t<=SECONDS:
            raise ValueError("Insufficient initial STOP interval")
        yield "11.12",d,"dedicated_stop",new/"cache"/f"back{d}"
        yield "11.12",d,"scheduled_stop_prefix",new/"cache"/f"{d}m1"


def measure(job):
    day,distance,role,cache = job
    meta = json.loads((cache/"metadata.json").read_text("utf-8"))
    path = Path(meta["source"])
    if meta["bytes"]!=path.stat().st_size:
        raise ValueError(f"Source differs from cache: {path}")
    mean,rms,qc = prefix_windows(path,"TC2")
    with np.load(cache/"features.npz") as z:
        np.testing.assert_allclose(mean,z["slow_mean"][:len(mean)],rtol=0,atol=1e-10)
        np.testing.assert_allclose(rms,z["broadband_rms"][:len(rms)],rtol=0,atol=1e-10)
    vals = indicators(mean,rms)
    rows = []
    for k,health in enumerate(meta["health"]):
        suspect = bool(health["automatic_suspect"])
        for name,value in zip(METRICS,vals[k]):
            rows.append(dict(day=day,distance_m=distance,case=cache.name,role=role,source=str(path),
                             channel=k+1,metric=name,value_v=value,eligible=not suspect,
                             automatic_bad=health["automatic_bad"],reason=health["health_reasons"]))
    print(f"{day} {cache.name}: {len(mean)} windows; preflight and cache check OK",flush=True)
    return rows,qc


def summarize(data):
    output = []
    for policy,mask in [("primary",data.eligible),("only_exclude_bad",~data.automatic_bad),
                        ("all_channels_diagnostic",np.full(len(data),True))]:
        d = data[mask]
        for (dist,ch,metric),sub in d.groupby(["distance_m","channel","metric"]):
            arrays = [sub[sub.day==day].value_v.to_numpy()*1e6 for day in ("11.11","11.12")]
            n1,n2 = (len(a) for a in arrays)
            mean1,mean2 = (a.mean() if len(a) else np.nan for a in arrays)
            df = sum(max(len(a)-1,0) for a in arrays)
            pool = sum(np.sum((a-a.mean())**2) for a in arrays if len(a))
            delta = mean2-mean1
            output.append(dict(policy=policy,distance_m=dist,channel=ch,metric=metric,
                               n_1111=n1,n_1112=n2,mean_1111_uv=mean1,mean_1112_uv=mean2,
                               s1_1111_uv=arrays[0].std(ddof=1) if n1>=2 else np.nan,
                               s1_1112_uv=arrays[1].std(ddof=1) if n2>=2 else np.nan,
                               s1_pooled_uv=np.sqrt(pool/df) if df else np.nan,df_s1=df,
                               day_delta_uv=delta,s2_uv=abs(delta)/np.sqrt(2) if n1>=2 and n2>=2 else np.nan,
                               df_s2=1 if n1>=2 and n2>=2 else 0))
    return pd.DataFrame(output)


def draw(data,summary):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axes=plt.subplots(3,3,figsize=(13,9),layout="constrained")
    for i,metric in enumerate(METRICS):
        for j,d in enumerate((2,3,4)):
            ax=axes[i,j]
            z=data[(data.metric==metric)&(data.distance_m==d)&data.eligible].copy()
            z["deviation_uv"]=(z.value_v-z.groupby("channel").value_v.transform("mean"))*1e6
            for day,offset,color in [("11.11",-.14,"#245f82"),("11.12",.14,"#af5f35")]:
                v=z[z.day==day]
                ax.scatter(v.channel+offset,v.deviation_uv,s=19,color=color,alpha=.75,label=day)
            ax.axhline(0,color=".6",lw=.7)
            ax.set(title=f"{d} m · {metric}",xticks=range(1,13),ylabel="相对本通道均值 (µV)")
            ax.grid(axis="y",alpha=.2)
    axes[0,0].legend(fontsize=8)
    fig.supxlabel("通道 · 每点为一次独立采集 · 原质检可疑值不画，见逐文件表")
    fig.savefig(OUT/"independent_records.png",dpi=150)
    plt.close(fig)
    s=summary[(summary.policy=="primary") & (summary.df_s2>0)]
    fig,axes=plt.subplots(1,3,figsize=(13,4.4),layout="constrained")
    for ax,metric in zip(axes,METRICS):
        for d,color in [(2,"#245f82"),(3,"#a45d38"),(4,"#1a8178")]:
            q=s[(s.distance_m==d)&(s.metric==metric)].set_index("channel").reindex(range(1,13))
            ax.plot(q.index,q.day_delta_uv,"o-",lw=.9,ms=4,color=color,label=f"{d} m")
        ax.axhline(0,color=".6",lw=.7)
        ax.set(title=metric,xticks=range(1,13),ylabel="11.12 均值减 11.11 均值 (µV)")
        ax.grid(axis="y",alpha=.2)
    axes[0].legend(fontsize=8)
    fig.supxlabel("每个日期至少有两份有效记录；缺点表示该通道不满足条件")
    fig.savefig(OUT/"day_difference.png",dpi=150)
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    todo=list(jobs())
    if len(todo)!=13:
        raise ValueError(f"Expected 13 acquisitions, got {len(todo)}")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(measure,todo))
    data=pd.DataFrame([r for rows,_ in results for r in rows])
    s=summarize(data)
    data.to_csv(OUT/"per_record.csv",index=False,float_format="%.12g")
    s.to_csv(OUT/"by_channel.csv",index=False,float_format="%.9g")
    pd.DataFrame([r for _,qc in results for r in qc]).to_csv(OUT/"preflight.csv",index=False)
    draw(data,s)


if __name__=="__main__":
    main()
