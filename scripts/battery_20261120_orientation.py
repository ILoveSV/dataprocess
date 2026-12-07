"""Compare front and side battery recordings using equal-duration windows."""
from itertools import combinations, product
import json

import numpy as np
import pandas as pd

from battery_20261120_extract import BANDS
from battery_20261120_stack import (
    DEST as STACK, OFFSETS, cycle_statistics, edge_statistics, phase_profiles, plt,
)
from battery_20261120_test import OUT, fit

DEST = OUT / "orientation_all_channels"
PERIOD = "period_uv"
LEVEL = "level_mv"
RMS = "broad_rms_dbv"
PHASE = "locked_phase_uv"
EDGE = "locked_edge_uv"
UP = "ch8_up_mv"
DOWN = "ch8_down_mv"
BAND_KEYS = [f"band_{lo}_{hi}_dbv2" for lo,hi in BANDS]
FOLLOW_UP = ((7,0),(10,1),(2,5),(6,7),(9,7))


def values():
    rows = json.loads((OUT/"inventory.json").read_text(encoding="utf-8"))
    cycles = pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    edges = pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    coarse = pd.read_csv(OUT/"ch8_edges.csv",dtype={"tag":str})
    win = np.hanning(40001)[:-1]
    factor = 2/(400000*np.dot(win,win))
    out = []
    for r in rows:
        tag,g = r["tag"],r["group"]
        if "背景" in g:
            continue
        seconds = 15 if "20s" in g else 50
        face = "side" if g.startswith("侧面") else "front"
        stop = 2+seconds
        sl = slice(20,10*stop)
        with np.load(OUT/"cache"/f"{tag}.npz") as z:
            t = (np.arange(10*seconds)+.5)/10
            v = z["dc"][sl]
            p = abs(fit(v,t,1/10.1))*1e6
            level = np.median(v,axis=0)*1000
            rms = 20*np.log10(np.median(np.hypot(z["rms"][sl],z["slow"][sl]),axis=0))
            bp = 10*np.log10(np.median(z["bp"][sl],axis=0)*factor)
            ms = z["ms_dc"].astype(float)*1e6
            cs = np.vstack((np.zeros(12),np.cumsum(ms,axis=0)))
        c = cycles[(cycles.tag==tag)&(cycles.state=="active")&(cycles.start_s>=2)&(cycles.end_s<=stop)]
        cc = [(round(a*1000),round(b*1000),round(d*1000),s) for a,b,d,s in
              c[["start_s","mid_s","end_s","starting_polarity"]].itertuples(index=False,name=None)]
        phase = cycle_statistics(phase_profiles(cs,cc))[1][0] if cc else np.full(12,np.nan)
        e = edges[(edges.tag==tag)&edges.edge_used&(edges.time_s>=2)&(edges.time_s<stop)]
        ee = [(round(k*1000),s) for k,s in e[["time_s","polarity"]].itertuples(index=False,name=None)]
        edge = edge_statistics(cs,ee)[1]["edge_null"][len(OFFSETS)//2] if ee else np.full(12,np.nan)
        record = pd.DataFrame({PERIOD:p, LEVEL:level, RMS:rms, PHASE:phase, EDGE:edge,
                               **dict(zip(BAND_KEYS,bp.T))})
        record = record.assign(tag=tag,face=face,seconds=seconds,ch=np.arange(1,13),
                               cycles=len(cc),edges=len(ee))
        ce = coarse[(coarse.tag==tag)&(coarse.time_s>=2)&(coarse.time_s<stop)].delta_mv
        record.loc[7,UP] = ce[ce>0].median()
        record.loc[7,DOWN] = -ce[ce<0].median()
        out.append(record)
    return pd.concat(out,ignore_index=True)


def summaries(data):
    metrics = [PERIOD, LEVEL, RMS, PHASE, EDGE,*BAND_KEYS, UP, DOWN]
    groups = data.melt(id_vars=["tag","face","seconds","ch"],value_vars=metrics,
                       var_name="metric").dropna()
    q = groups.groupby(["seconds","ch","metric","face"]).value.agg(["median","min","max","size"])
    q = q.unstack("face")
    q.columns = [f"{stat}_{face}" for stat,face in q]
    q = q.reset_index()
    q["side_minus_front"] = q.median_side-q.median_front
    return groups,q


def exact_screen(groups):
    v = groups.pivot(index=["seconds","tag","face"],columns=["metric","ch"],values="value")
    v = v.dropna(axis=1)
    seconds = v.index.get_level_values("seconds").to_numpy()
    face = v.index.get_level_values("face").to_numpy()
    x = v.to_numpy()
    idx = [np.flatnonzero(seconds==t) for t in (15,50)]
    scale = np.sqrt(np.mean([np.var(x[i],axis=0) for i in idx],axis=0))
    scale = np.maximum(1e-10,scale)

    def statistic(sides):
        return np.mean([x[i[sides[i]]].mean(0)-x[i[~sides[i]]].mean(0) for i in idx],axis=0)/scale

    observed = statistic(face=="side")
    null = []
    for selected in product(*(combinations(i,int((face[i]=="side").sum())) for i in idx)):
        sides = np.zeros(len(v),dtype=bool)
        sides[list(selected[0]+selected[1])] = True
        null.append(np.abs(statistic(sides)))
    null = np.array(null)
    p_raw = (null+1e-10>=np.abs(observed)).mean(0)
    p_adjusted = (null.max(1)[:,None]+1e-10>=np.abs(observed)).mean(0)
    return pd.DataFrame(dict(metric=v.columns.get_level_values("metric"),
                             ch=v.columns.get_level_values("ch"),std_contrast=observed,
                             label_arrangements=len(null),p_raw=p_raw,p_screen=p_adjusted))


def band_lock(data):
    cycles = pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    result = []
    for r in data[data.ch==1].itertuples(index=False):
        c = cycles[(cycles.tag==r.tag)&(cycles.state=="active")&
                   (cycles.start_s>=2)&(cycles.end_s<=2+r.seconds)]
        cc = [(round(a*1000),round(b*1000),round(d*1000),s) for a,b,d,s in
              c[["start_s","mid_s","end_s","starting_polarity"]].itertuples(index=False,name=None)]
        if not cc:
            continue
        with np.load(OUT/"cache"/f"{r.tag}.npz") as z:
            p = z["bp"]
            bands = 10*np.log10(np.column_stack([p[:,ch-1,i] for ch,i in FOLLOW_UP]))
        # The cached power is one estimate per 0.1 s bin, treated as piecewise constant.
        cs = np.vstack((np.zeros(len(FOLLOW_UP)),np.cumsum(np.repeat(bands,100,axis=0),axis=0)))
        lock = cycle_statistics(phase_profiles(cs,cc))[1][0]
        for (ch,i),v in zip(FOLLOW_UP,lock):
            result.append(dict(tag=r.tag,face=r.face,seconds=r.seconds,ch=ch,band=BAND_KEYS[i],
                               cycles=len(cc),locked_difference_db=v))
    return pd.DataFrame(result)


def plot(data, summary):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axes = plt.subplots(2,2,figsize=(12,7),layout="constrained")
    for ax,t in zip(axes[0],(15,50)):
        d = data[(data.seconds==t)&(data.ch!=8)]
        for face,offset,col,label in [("front",-.12,"#24698b","正面"),("side",.12,"#b45b32","侧面")]:
            z=d[d.face==face]
            ax.scatter(z.ch+offset,z[PERIOD],s=18,color=col,alpha=.75,label=label)
        ax.set(title=f"{t} s 等长：约 0.1 Hz 周期成分（CH8 单列）",
               ylabel="一次谐波峰值 (µV)",xticks=range(1,13))
        ax.grid(axis="y",alpha=.25)
    axes[0,0].legend(fontsize=8)
    ax=axes[1,0]
    for face,offset,col in [("front",-.12,"#24698b"),("side",.12,"#b45b32")]:
        d=data[(data.ch==8)&(data.face==face)]
        ax.scatter(d.seconds.map({15:1,50:2})+offset,d[PERIOD]/1000,color=col,s=25)
    ax.set(title="CH8 的周期成分",ylabel="一次谐波峰值 (mV)",xticks=(1,2),
           xticklabels=("15 s 等长","50 s 等长"),xlim=(.6,2.4))
    ax.grid(axis="y",alpha=.25)
    ax=axes[1,1]
    for t,col in [(15,"#687e99"),(50,"#188478")]:
        d=summary[(summary.seconds==t)&(summary.metric==RMS)]
        ax.plot(d.ch,d.side_minus_front,"o-",ms=4,label=f"{t} s 等长",color=col)
    ax.axhline(0,color=".5",lw=.8)
    ax.set(title="宽带波动：侧面中位数减正面中位数",ylabel="RMS 差 (dB)",xticks=range(1,13))
    ax.legend(fontsize=8)
    fig.suptitle("TC2 电池标定 · 2 m · 正面与侧面（每个点为一份记录或组间差）")
    fig.savefig(DEST/"orientation.png",dpi=150)
    plt.close(fig)


def main():
    DEST.mkdir(exist_ok=True)
    d=values()
    groups,s=summaries(d)
    d.to_csv(DEST/"per_record.csv",index=False,float_format="%.8g")
    s.to_csv(DEST/"front_side.csv",index=False,float_format="%.8g")
    exact_screen(groups).to_csv(DEST/"orientation_screen.csv",index=False,float_format="%.8g")
    band_lock(d).to_csv(DEST/"band_lock_follow_up.csv",index=False,float_format="%.8g")
    plot(d,s)


if __name__=="__main__":
    main()
