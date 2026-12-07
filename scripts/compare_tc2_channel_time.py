"""Compare TC2 channel effects and time variation using fixed 0.1 s background windows."""
import json

import numpy as np
import pandas as pd

from plot_battery_background_scales import ARCHIVE, BASE, aggregate
from plot_battery_three_channel_80s import BATTERY
from shape_plots import plt

OUT=BATTERY/"channel_vs_time"
ORDINARY=(1,4,5)
COLORS={1:"#68518a",4:"#126a77",5:"#ad5029"}


def input_records():
    for tag in ("150341","150823"):
        with np.load(BATTERY/"ch8_rms_stack/moments_1ms"/f"{tag}.npz") as z:
            vals=[aggregate(z["mean_v"][:,i],z["variance_v2"][:,i],100) for i in range(12)]
        m,r=(np.column_stack(a) for a in zip(*vals))
        yield "11.20 电池空白",tag,m,r,set(ORDINARY)
    for path in sorted((ARCHIVE/"cache").glob("20261124163[46]*.json")):
        meta=json.loads(path.read_text("utf-8"))
        if meta["detector"]!="TC2" or meta["condition"]!="空白背景": continue
        with np.load(path.with_suffix(".npz")) as z:
            vals=[aggregate(z["mean"][:,i],z["rms"][:,i]**2,100) for i in range(12)]
        m,r=(np.column_stack(a) for a in zip(*vals))
        good={int(c) for c in meta["result"]["channels"].split(";")}
        yield "11.24 样件空白",path.stem[8:14],m,r,good
    pump=BASE/"experiments/20261112_pump"
    labels=pd.read_csv(pump/"inventory.csv").set_index("case")
    for case in ("back2","back3","back4"):
        assert labels.loc[case,"role"]=="powered_stop"
        suspect={int(v) for v in labels.loc[case,"suspect"].split(";")}
        with np.load(pump/"cache"/case/"features.npz") as z:
            yield "11.12 水泵停机",case,z["slow_mean"],z["broadband_rms"],set(ORDINARY)-suspect


def summarize(m,r):
    c=float(np.median(m)); q=(m-c)*1e6
    return dict(level_v=c,mean_min_v=float(m.min()),mean_max_v=float(m.max()),
        mean_min_offset_uv=float(q.min()),mean_max_offset_uv=float(q.max()),mean_span_uv=float(np.ptp(q)),
        mean_p90_p10_uv=float(np.diff(np.quantile(q,[.1,.9]))[0]),
        rms_min_mv=float(r.min()*1000),rms_median_mv=float(np.median(r)*1000),
        rms_max_mv=float(r.max()*1000),rms_span_uv=float(np.ptp(r)*1e6))


def effects(m):
    """Descriptive SS fractions in a balanced block x channel table; no significance test."""
    grand=m.mean(); by_time=m.mean(axis=1,keepdims=True); by_channel=m.mean(axis=0,keepdims=True)
    parts=np.array([m.shape[0]*np.sum((by_channel-grand)**2),
                    m.shape[1]*np.sum((by_time-grand)**2),
                    np.sum((m-by_time-by_channel+grand)**2)])
    np.testing.assert_allclose(parts.sum(),np.sum((m-grand)**2),rtol=1e-7)
    return parts/parts.sum()


def historical():
    d=BASE/"analysis/background_period_inventory"
    inventory=json.loads((d/"inventory.json").read_text("utf-8"))
    quality=pd.read_csv(d/"shape_classes.csv",dtype={"key":str}).set_index(["key","ch"])
    rows=[]
    for item in inventory:
        key=item["key"]
        if item["detector"]!="TC2" or item["stop_prefix"] or key.endswith("_archive"): continue
        if item["family"] not in ("pump","tank_electric"): continue
        if item["family"]=="pump" and item["day"]=="2026-11-12": continue  # Primary files above have stronger channel QC.
        path=d/"cache"/f"{key}.npz"
        if not path.exists() or any(quality.loc[(key,ch),"shape"]!="ordinary" for ch in ORDINARY): continue
        with np.load(path) as z:
            if len(z["mean"])<120: continue
            m=z["mean"][20:120]; r=z["rms"][20:120]
        for ch in ORDINARY:
            rows.append(dict(key=key,day=item["day"],family=item["family"],label=item["label"],
                             channel=ch,**summarize(m[:,ch-1],r[:,ch-1])))
    return pd.DataFrame(rows)


def ranks(tab,group,key):
    metrics=("level_v","mean_max_offset_uv","mean_min_offset_uv","mean_span_uv","rms_median_mv")
    rows=[]
    for g,s in tab.groupby(group,sort=False):
        for f in metrics:
            p=s.pivot(index=key,columns="channel",values=f).dropna()
            if p.empty: continue
            ordered=np.argsort(p.to_numpy(),axis=1)
            order=["<".join(str(p.columns[i]) for i in choices) for choices in ordered]
            for value,n in pd.Series(order).value_counts().items():
                rows.append(dict(group=g,metric=f,ascending_order=value,count=n,files=len(p)))
    return pd.DataFrame(rows)


def figures(ten,blocks):
    fig,axes=plt.subplots(1,3,figsize=(15,5.3),layout="constrained")
    ids=ten.record.drop_duplicates().tolist()
    for i,(ax,metric,title,ylabel) in enumerate(zip(axes,
            ("level_v","mean_span_uv","rms_median_mv"),
            ("绝对工作点","围绕本通道工作点的均值跨度","窗内去均值 RMS 中位数"),
            ("V","µV（最大窗均值减最小窗均值）","mV"))):
        for ch in ORDINARY:
            a=ten[ten.channel.eq(ch)].set_index("record")[metric].reindex(ids)
            ax.scatter(np.arange(len(ids))+(ch/2-1.5)*.09,a,color=COLORS[ch],label=f"CH{ch}",s=35)
        ax.set(title=title,ylabel=ylabel,xticks=np.arange(len(ids)),xticklabels=ids)
        ax.tick_params(axis="x",labelrotation=48)
        ax.ticklabel_format(style="plain",useOffset=False,axis="y")
    axes[0].legend(ncol=3,fontsize=9,frameon=False)
    fig.suptitle("同样 10 s 长度的 TC2 对照｜每点为一条记录的一个通道\n"
                 "11.20 电池空白、11.24 样件空白、11.12 水泵通电停机；不纳入 back4 可疑 CH4",fontsize=14)
    fig.savefig(OUT/"matched_records.png",dpi=170); plt.close(fig)

    d=blocks[blocks.record.eq("150341")]
    fig,axes=plt.subplots(1,3,figsize=(14,4.6),layout="constrained")
    for ax,metric,title in zip(axes,("mean_min_offset_uv","mean_max_offset_uv","rms_median_mv"),
                              ("每 10 s 内的最低窗均值","每 10 s 内的最高窗均值","每 10 s 内的 RMS 中位数")):
        for ch in ORDINARY:
            q=d[d.channel.eq(ch)]
            ax.plot(q.block_start_s,q[metric],"o-",color=COLORS[ch],label=f"CH{ch}")
        ax.set(title=title,xlabel="10 s 段的起点（s）",ylabel="mV" if "rms" in metric else "相对各道 80 s 工作点（µV）")
        ax.ticklabel_format(style="plain",useOffset=False,axis="y")
    axes[0].legend(ncol=3,fontsize=8,frameon=False)
    fig.suptitle("11.20 长空白：均值极值会随时间段换位，RMS 高低顺序保持",fontsize=14)
    fig.savefig(OUT/"equal_10s_blocks.png",dpi=170); plt.close(fig)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    long_rows=[]; matched=[]; spans=[]; blocks=[]; components=[]
    for group,key,m,r,good in input_records():
        assert len(m)==len(r) and len(m)>=120
        channels=[ch for ch in ORDINARY if ch in good]
        for ch in channels:
            j=ch-1
            matched.append(dict(group=group,record=key,channel=ch,**summarize(m[20:120,j],r[20:120,j])))
            if len(m)>=800:
                long_rows.append(dict(group=group,record=key,channel=ch,**summarize(m[:800,j],r[:800,j])))
        if len(channels)!=3: continue
        idx=np.array(channels)-1
        for n in (100,800):
            if len(m)<n: continue
            sl=slice(20,120) if n==100 else slice(0,n)
            mm=m[sl,idx]; rr=r[sl,idx]
            spans.append(dict(group=group,record=key,seconds=n/10,
                              channel_dc_span_uv=float(np.ptp(np.median(mm,axis=0))*1e6),
                              time_dc_span_uv=float(np.median(np.ptp(mm,axis=0))*1e6),
                              channel_rms_span_uv=float(np.ptp(np.median(rr,axis=0))*1e6),
                              time_rms_span_uv=float(np.median(np.ptp(rr,axis=0))*1e6)))
        # Fixed-length blocks within a record; centre mean offsets once per study span, not per block.
        nblocks=min(8,len(m)//100)
        if nblocks<2: continue
        mm=m[:100*nblocks,idx]; rr=r[:100*nblocks,idx]
        c=np.median(mm,axis=0)
        centered=(mm-c)*1e6
        for k in range(nblocks):
            for j,ch in enumerate(channels):
                a=centered[k*100:(k+1)*100,j]; b=rr[k*100:(k+1)*100,j]
                blocks.append(dict(group=group,record=key,block_start_s=k*10,channel=ch,
                    mean_min_offset_uv=a.min(),mean_max_offset_uv=a.max(),mean_span_uv=np.ptp(a),
                    rms_median_mv=np.median(b)*1000))
        t=pd.DataFrame(blocks); t=t[t.record.eq(key)]
        for metric in ("mean_min_offset_uv","mean_max_offset_uv","mean_span_uv","rms_median_mv"):
            by,when,inter=effects(t.pivot(index="block_start_s",columns="channel",values=metric).to_numpy())
            components.append(dict(record=key,group=group,metric=metric,nblocks=nblocks,
                                   channel_fraction=by,common_block_fraction=when,interaction_fraction=inter))

    tables={"matched_10s":pd.DataFrame(matched),"long_80s":pd.DataFrame(long_rows),
            "span_comparison":pd.DataFrame(spans),"time_blocks":pd.DataFrame(blocks),
            "block_variation":pd.DataFrame(components),"historical_ordinary_10s":historical()}
    h=tables["historical_ordinary_10s"].copy()
    h["stratum"]=h["family"]+" / "+h["day"]+" / "+h["label"]
    tables["historical_ranks"]=ranks(h,"stratum","key")
    tables["matched_ranks"]=ranks(tables["matched_10s"],"group","record")
    for name,table in tables.items(): table.to_csv(OUT/f"{name}.csv",index=False,encoding="utf-8-sig")
    figures(tables["matched_10s"],tables["time_blocks"])
    for key in ("span_comparison","block_variation"):
        print(tables[key].round(5).to_string(index=False))
    print(h.groupby(["family","day","label"]).key.nunique().to_string())


if __name__=="__main__":
    main()
