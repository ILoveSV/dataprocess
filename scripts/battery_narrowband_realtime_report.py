"""Frozen CH6 42.23 kHz causal replay and temporal-transfer checks."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.fft import rfft

from battery_20261120_test import sections
from battery_reference_spectra import DEST as NOV20, FS, SIZE, BANDS
from haishi_20261125_battery_compare import NOMINAL, balance, fit_ch8_dc, paired_power
from haishi_20261125_battery_narrowband import DEST as NOV25
from shape_plots import plt

ANALYSIS=NOV20.parents[1]
NOV24=ANALYSIS/"smu_comprehensive_20261124/haishi_multichannel"
OUT=ANALYSIS/"battery_narrowband_realtime_report_20261126"
CUTS=(1,2)
TARGET=BANDS[1]
HANN=np.hanning(SIZE+1)[:-1]
P_SCALE=2/(FS*np.dot(HANN,HANN))*(FS/SIZE)


def save(name,x):
    (OUT/name).write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")


def causal(times,x,threshold,confirm):
    state=None
    pending=None
    streak=0
    states=[];events=[]
    for t,v in zip(times,x):
        new=bool(v>threshold)
        if new==state:
            streak=0
        elif new!=pending:
            pending,streak=new,1
        else:
            streak+=1
        if streak>=confirm:
            if state is not None:
                events.append((float(t),new))
            state=new
            streak=0
        states.append(-1 if state is None else int(state))
    return np.array(states),events


def pick_threshold():
    src=pd.read_csv(NOV20/"ch06_raw_predictions.csv",dtype={"tag":str})
    active=src[src.state.eq("active") & src.label.ne(0)]
    by_file=active.assign(db=20*np.log10(active.rms_uv)).groupby(["tag","label"]).db.median().unstack()
    return float(10**(by_file.median().mean()/20))


def background_summary(states,time,regions):
    keep=np.logical_or.reduce([(time-.2>=lo-1e-9)&(time<=hi+1e-9) for lo,hi in regions])
    positive=(states==1)&keep
    runs=positive & ~np.r_[False,positive[:-1]]
    return dict(bg_windows=int(keep.sum()),bg_high=int(positive.sum()),bg_high_runs=int(runs.sum()))


def replay_nov20(threshold):
    inventory=json.loads((NOV20.parent/"inventory.json").read_text("utf-8"))
    edges=pd.read_csv(NOV20.parent/"ch8_triggered_stack/edges.csv",dtype={"tag":str})
    info=[];demos={};refs=[]
    for row in inventory:
        tag=row["tag"]
        with np.load(NOV20/"spectral_cache"/f"{tag}.npz") as z:
            x=np.sqrt(paired_power(z["bandpower"][:,5,1]))*1e6
        with np.load(NOV20.parent/"cache"/f"{tag}.npz") as z:
            dc=z["dc"][:,7]*1e3
        t=(np.arange(len(x))+1)*.2
        region=sections(row["group"],row["duration_s"])
        eligible=edges[edges.tag.eq(tag)&edges.edge_used]
        for confirm in CUTS:
            st,ev=causal(t,x,threshold,confirm)
            used=set(); lag=[];matched=0
            for r in eligible.itertuples():
                deltas=[(i,a-r.time_s) for i,(a,flag) in enumerate(ev) if i not in used
                        and flag==(r.polarity<0) and -.25<=a-r.time_s<=1.0]
                hit=min(deltas,key=lambda p:abs(p[1])) if deltas else None
                if hit:
                    used.add(hit[0]);lag.append(hit[1]);matched+=1
                refs.append(dict(tag=tag,confirm=confirm,ref_edge_s=float(r.time_s),down=bool(r.polarity<0),
                                 diff_s=hit[1] if hit else None))
            # Use the same 3.05 s interior as the reference edge audit.
            inside=[(i,a) for i,(a,flag) in enumerate(ev) if any(k=="active" and lo+3.05<=a<=hi-3.05
                        for k,lo,hi in region)]
            nearby=edges[edges.tag.eq(tag)&~edges.edge_used]
            unmatched=sum(i not in used and not np.any(abs(nearby.time_s-a)<=1) for i,a in inside)
            bg=[(lo,hi) for k,lo,hi in region if k=="bg"]
            result=background_summary(st,t,bg) if bg else dict(bg_windows=0,bg_high=0,bg_high_runs=0)
            info.append(dict(tag=tag,confirm=confirm,group=row["group"],ref_edges=len(eligible),matched=matched,
                             extra_active_switches=unmatched,**result))
            if confirm==2 and tag=="154256":
                demos["nov20"]=(t,x,st,dc,eligible.time_s.tolist(),"11.20 TC2 侧面循环 → 背景 · 154256")
    save("nov20_replay_by_file.json",info)
    save("nov20_replay_reference_edges.json",refs)
    return info,refs,demos


def intervals(meta,dc,t):
    if meta["background"]:
        return None,None,"blank"
    tt=(np.arange(len(dc))+.5)/10
    truth=fit_ch8_dc(tt,dc) if meta["device"]=="TC2" else None
    slots=truth[3] if truth is not None else NOMINAL
    mask=balance(t,slots)
    if mask is None and truth is None:
        mask=balance(t,NOMINAL,min_count=2)
    return mask,([truth[1],truth[2]] if truth else None),("CH8_DC" if truth else "nominal")


def group_results(meta,x,dc,threshold):
    t=(np.arange(len(x))+1)*.2
    mask,ref,label=intervals(meta,dc,t-.1)
    rows=[]
    for confirm in CUTS:
        state,edges=causal(t,x,threshold,confirm)
        if mask is not None:
            total=[int(m.sum()) for m in mask]
            high=[int(((state==1)&m).sum()) for m in mask]
            med=[float(np.median(x[m])) for m in mask]
        else:
            total=high=med=None
        bg=background_summary(state,t,[(0,t[-1])]) if meta["background"] else {}
        rows.append(dict(tag=meta["tag"],device=meta["device"],condition=meta["condition"],background=meta["background"],
                         reference=label,ref_edges=ref,confirm=confirm,windows=total,above=high,median_uv=med,
                         edges=edges,**bg))
    return rows,(t,x,state,dc,ref or [],f"{meta['device']} {meta['condition']} · {meta['tag'][-6:]}")


def nov25(threshold):
    meta=json.loads((NOV25/"inventory.json").read_text("utf-8"))
    info=[];demo=None
    for row in meta:
        with np.load(NOV25/"cache"/f"{row['tag']}.npz") as z:
            f=z["local_hz"]
            band=(f>=TARGET[0])&(f<=TARGET[1])
            data=np.sqrt(paired_power(z["local"][:,5,band].sum(-1)))*1e6
            dc=z["dc"][:,7]*1e3
        rows,ex=group_results(row,data,dc,threshold)
        info.extend(rows)
        if demo is None and row["condition"].endswith("/8V-1.6m"):
            demo=ex
    save("nov25_frozen_threshold.json",info)
    return info,demo


def nov24(threshold):
    listed=pd.read_csv(NOV24/"records.csv")
    roots=(Path("D:/Lab/raw/海试样件/403测试-距离1.63m"),Path("E:/水下信号探测/海试样件/403测试"))
    points={}
    for root in roots[::-1]:
        points.update({p.name:p for p in root.rglob("20261124*.tdms")})
    audited=[]
    for r in listed.itertuples():
        name=Path(r.source).name
        path=points.get(name)
        if path is None:
            print("NOV24 missing",name,flush=True)
            continue
        with TdmsFile.open(path) as td:
            g,=td.groups()
            ch=g.channels()[5]
            if not np.isclose(ch.properties["wf_increment"]*FS,1) or len(ch)!=round(r.duration_s*FS):
                raise ValueError(f"Archive metadata does not match {path}")
            lo,hi=(x//10 for x in TARGET)
            n=len(ch)//SIZE
            p=[]
            for a in range(0,n,80):
                b=min(n,a+80)
                x=ch[a*SIZE:b*SIZE].reshape(-1,SIZE)
                z=rfft((x-x.mean(1)[:,None])*HANN,axis=1)
                p.extend((abs(z[:,lo:hi+1])**2).sum(1)*P_SCALE)
        with np.load(NOV24/"cache"/f"{r.tag}.npz") as z:
            dc=z["mean"][:n*100,7].reshape(n,100).mean(1)*1e3
        meta=dict(tag=str(r.tag),device=r.detector,condition=r.condition,background="背景" in r.condition)
        rows,_=group_results(meta,np.sqrt(paired_power(np.asarray(p)))*1e6,dc,threshold)
        audited.extend(rows)
        print("NOV24",r.tag,r.detector,r.condition,flush=True)
    save("nov24_frozen_threshold.json",audited)
    return audited


def draw(threshold,examples):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,
                         "axes.spines.top":False,"axes.spines.right":False})
    fig,axes=plt.subplots(3,2,figsize=(13.1,7.8),layout="constrained",sharex="col",
                          height_ratios=(1,1.2,.55))
    for j,(t,x,state,dc,ref,title) in enumerate(examples):
        for a in axes[:,j]:
            for e in ref:a.axvline(e,color="#91735a",ls="--",lw=.7,alpha=.7)
            a.grid(axis="y",alpha=.18)
        axes[0,j].plot((np.arange(len(dc))+.5)*.1,dc,lw=.9,color="#4b5563")
        axes[0,j].set_title(title,loc="left",fontsize=10.5)
        axes[0,j].ticklabel_format(useOffset=False,axis="y")
        axes[1,j].plot(t,x,lw=1.0,color="#176e83")
        axes[1,j].axhline(threshold,color="#946246",ls=":",lw=1,label=f"固定阈值 {threshold:.2f} µV")
        axes[1,j].legend(loc="upper right",fontsize=8)
        axes[2,j].step(t,np.where(state<0,np.nan,state),where="post",lw=1.25,color="#395886")
        axes[2,j].set(yticks=[0,1],yticklabels=["低","高"],ylim=(-.3,1.3),xlabel="采集开始后的时间（s）")
    for a,l in zip(axes[:,0],["CH8 电压均值（mV）","CH6 窄带 RMS（µV）","CH6 判定"]): a.set_ylabel(l)
    fig.suptitle("电池标定：固定 42.23 kHz 特征的因果回放\n"
                 "每 0.2 s 窗结束才出数；连续 2 窗确认。竖虚线仅为 CH8 对照，不输入判定。",fontsize=15)
    fig.savefig(OUT/"ch6_realtime_examples.png",dpi=155)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    threshold=pick_threshold()
    a,e,examples=replay_nov20(threshold)
    b,example=nov25(threshold)
    draw(threshold,[examples["nov20"],example])
    save("replay_rule.json",dict(threshold_uv=threshold,centers_included_hz=list(range(TARGET[0],TARGET[1]+1,10)),
                                 output_window_s=.2,confirm_windows=list(CUTS),reference_match_s=[-.25,1.]))
    print("threshold",threshold, "20",len(a), "25",len(b),flush=True)
    nov24(threshold)


if __name__=="__main__":
    main()
