"""Three-scale tank RMS on CH5–CH8, with blank and prior-positive comparisons."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np
import pandas as pd

from battery_20261120_rms_stack import SCALES, sliding_rms, plt
from battery_rms_moments import read_moments

ROOT = Path("D:/Lab/raw/水下信号探测")
EXP = Path(__file__).resolve().parents[1]/"experiments/202611_tank_e"
DEST = EXP/"salt_tc2_5kv_rms"
BASE = "水桶多通道测试数据/TC2/"
TARGET = BASE+"加盐TC2/多通道/"
CHANNELS = (5,6,7,8)


def sources():
    inv = pd.read_csv(EXP/"array_records.csv")
    groups = {"5kv":TARGET+"5kv","5kv_shield":TARGET+"5kv/屏蔽",
              "blank":BASE+"20261109 先前确定的位置（中间）外侧/空白背景",
              "positive":TARGET+"16kv"}
    result = []
    for label,group in groups.items():
        records = inv[inv.group.eq(group)]
        if label=="positive":
            records = records[records.clusters.gt(0)]
        result.extend((label,ROOT/rel) for rel in records.path)
    return result


def read(job):
    label,path = job
    mean,var,qc = read_moments(path)
    x,v = mean[:,4:8],var[:,4:8]
    out = dict(label=label,tag=path.name[8:14],path=str(path),qc=qc,mu=x,scales={})
    for w in SCALES:
        a,fast = sliding_rms(x,v,w)
        # Use full windows for all summaries, including the entire available trace.
        base = np.nanmedian(a[:2000],axis=0)
        out["scales"][w] = (a*1000,base*1000,20*np.log10(a/base),fast*1000)
    print(f"{label}: {path.name}",flush=True)
    return out


def report(data):
    rows,multi = [],[]
    for w in SCALES:
        # Empirical comparison limits, not a calibrated false-alarm threshold.
        limits = np.max([np.nanmax(d["scales"][w][2],axis=0) for d in data if d["label"]=="blank"],axis=0)
        for d in data:
            a,base,db,fast = d["scales"][w]
            hits = np.sum(db[:,:3]>limits[:3],axis=1)>=2
            indices = np.flatnonzero(hits)
            clusters = 0 if not indices.size else 1+int((np.diff(indices)>20).sum())
            multi.append(dict(group=d["label"],tag=d["tag"],window_ms=w,
                              two_of_three_ms=len(indices),clusters=clusters,
                              first_s=indices[0]/1000 if indices.size else None,
                              last_s=indices[-1]/1000 if indices.size else None))
            for j,ch in enumerate(CHANNELS):
                k = np.nanargmax(a[:,j])
                rows.append(dict(group=d["label"],tag=d["tag"],ch=ch,window_ms=w,
                                 rms_ref_mv=base[j],median_mv=np.nanmedian(a[:,j]),peak_mv=a[k,j],
                                 peak_s=k/1000,peak_db=db[k,j],blank_max_db=limits[j],
                                 within_ms_at_peak_mv=fast[k,j],
                                 within_ms_ref_mv=np.nanmedian(fast[:2000,j]),
                                 between_ms_variance_fraction=1-(fast[k,j]/a[k,j])**2,
                                 middle_vs_start_db=np.nanmedian(db[2000:-2000,j]),
                                 end_vs_start_db=np.nanmedian(db[-2000:,j])))
    pd.DataFrame(rows).to_csv(DEST/"summary.csv",index=False,float_format="%.8g")
    pd.DataFrame(multi).to_csv(DEST/"coincidence.csv",index=False)


def draw(data,w):
    selected = [r for r in data if r["label"] in ("5kv","5kv_shield")]
    fig,axes = plt.subplots(len(selected),4,figsize=(14,10),layout="constrained")
    for row,d in zip(axes,selected):
        a,_,_,_=d["scales"][w]
        t = np.arange(len(a))/1000
        for j,ax in enumerate(row):
            ax.plot(t,a[:,j],lw=.65,color="#167788")
            ax.set(title=f'CH{CHANNELS[j]} | {d["tag"]}'+(" · 屏蔽" if d["label"]=="5kv_shield" else ""),
                   ylabel="RMS (mV)",xlim=(0,t[-1]))
            ax.ticklabel_format(axis="y",style="plain",useOffset=False)
    fig.suptitle(f"TC2 加盐 5 kV · {w} ms 滑窗去均值 RMS · 各通道独立纵轴")
    fig.supxlabel("相对采集开始的时间 (s)")
    fig.savefig(DEST/f"rms_{w}ms.png",dpi=145)
    plt.close(fig)


def main():
    DEST.mkdir(exist_ok=True)
    jobs = sources()
    counts = {k:sum(g==k for g,_ in jobs) for k in ("5kv","5kv_shield","blank","positive")}
    if counts!={"5kv":5,"5kv_shield":1,"blank":5,"positive":1}:
        raise ValueError(f"Unexpected file selection: {counts}")
    with ThreadPoolExecutor(max_workers=2) as pool:
        data = list(pool.map(read,jobs))
    (DEST/"preflight.json").write_text(json.dumps(
        [{"source":r["path"],"group":r["label"],"qc":r["qc"]} for r in data],
        ensure_ascii=False,indent=2),encoding="utf-8")
    report(data)
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    for w in SCALES:
        draw(data,w)


if __name__=="__main__":
    main()
