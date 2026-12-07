"""Check periodic waveform shape around water-tank events and pump states."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from nptdms import TdmsFile

from audit_intrinsic_waveform_fingerprint import center_frequency, coefficients, unit
from background_state_spectra import FS, INV, ROOT

OUT = ROOT/"analysis/receiver_response_model_20261127"
TANK = ROOT/"experiments/202611_tank_e"
RAW = Path("D:/Lab/raw/透明器件")
CH = (2,3,5,6,7,9,10)
OFFSETS = (-.45,-.25,.15,.35)


def pump():
    path = ROOT/"analysis/intrinsic_waveform_fingerprint/pump_shape_probe.csv"
    q = pd.read_csv(path,dtype={"day":str,"case":str})
    a = q.groupby(["day","record","case","ch","state"]).distance.median().unstack()
    results=[]
    for state in ("RUN30","RUN50"):
        b=a[["STOP",state]].dropna().reset_index()
        b=b.rename(columns={state:"run","STOP":"stop"})
        b["delta"]=b.run-b.stop
        b["state"]=state
        results.append(b)
    return pd.concat(results,ignore_index=True)


def read_part(ch,t0,t1):
    return np.asarray(ch[round(t0*FS):round(t1*FS)],dtype=float)


def local_window(ch,t,anchor):
    x=read_part(ch,t,t+.1)
    if len(x)!=FS//10 or not np.isfinite(x).all() or np.max(abs(np.diff(x)))>.2:
        return None
    f=center_frequency(x,anchor)
    if abs(f-anchor)>=145:
        return None
    c=coefficients(x,f)
    left,right=np.array_split(x,2)
    if np.linalg.norm(unit(coefficients(left,f))-unit(coefficients(right,f)))>.2:
        return None
    return f,c,float(x.mean())


def inspect(r,t,condition,anchor,event_file):
    path=RAW/r.path
    assert path.stat().st_size==r.bytes
    with TdmsFile.open(path) as td:
        group,=td.groups()
        channels=group.channels()
        assert len(channels)==12 and not td.file_status.incomplete_final_segment
        good=set(map(int,r.channels.split(";")))
        for c in sorted(set(CH)&good):
            ch=channels[c-1]
            assert np.isclose(ch.properties["wf_increment"]*FS,1)
            assert ch.properties["NI_ChannelName"]==f"cDAQ9188-1855C19Mod{(c-1)//4+1}/ai{(c-1)%4}"
            x=read_part(ch,t-.005,t+.005)
            a=[local_window(ch,t+d,anchor[c]) for d in OFFSETS]
            if any(w is None for w in a):
                continue
            f,coef,dc=zip(*a)
            # Arbitrary time-origin phase and overall amplitude are removed for shape only.
            z=unit(np.stack(coef))
            sb,sa=z[:2].mean(0),z[2:].mean(0)
            yield dict(file=r.filename,event_file=event_file,condition=condition,time_s=t,ch=c,
                       center_max_step_v=np.max(abs(np.diff(x))),
                       shape_before=np.linalg.norm(z[1]-z[0]),shape_after=np.linalg.norm(z[3]-z[2]),
                       shape_pre_post=np.linalg.norm(sa-sb),
                       freq_shift_hz=np.mean(f[2:])-np.mean(f[:2]),
                       dc_shift_mv=1e3*(np.mean(dc[2:])-np.mean(dc[:2])),
                       periodic_rms_shift_db=20*np.log10(np.linalg.norm(coef[2:])/np.linalg.norm(coef[:2])))


def tank():
    f=pd.read_csv(TANK/"array_records.csv")
    f=f[f.ni_first.str.contains("1855C19")].sort_values("wf_start_time")
    hi=f[f.group.str.contains("盐水") & f.group.str.contains("15kv",case=False)]
    assert len(hi)==8
    e=pd.read_csv(TANK/"array_events.csv")
    assert hi.endpoint_clusters.gt(0).all()
    b=f[f.group.str.contains("空桶|空白") & f.clusters.eq(0)]
    inv=pd.read_csv(INV)
    inv=inv[inv.detector.eq("TC1")&inv.family.eq("tank_electric")&inv.verified&inv.ch.isin(CH)]
    default=inv.groupby("ch").frequency_hz.median().to_dict()
    used=set()
    rows=[]
    for r in hi.itertuples():
        ref=e[e.filename.eq(r.filename)].sort_values(["score","t_s"],ascending=[False,True]).iloc[0]
        t=ref.t_s
        if not (.5<t<r.duration_s-.5):
            continue
        axis="西北" if "西北" in r.group else "正北"
        candidates=b[b.group.str.contains(axis)&~b.filename.isin(used)&(b.duration_s>t+.5)]
        c=next(candidates.iloc[::-1].itertuples())
        used.add(c.filename)
        for record,kind in [(r,"strong_event"),(c,"historical_pseudo")]:
            a=inv[inv.key.eq(record.filename[:14])].set_index("ch").frequency_hz.to_dict()
            rows.extend(inspect(record,t,kind,{**default,**a},r.filename))
        print(r.filename,flush=True)
    return pd.DataFrame(rows)


def plot(pump_pairs,event_summary):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axes=plt.subplots(1,3,figsize=(13,4),layout="constrained")
    for ax,field,title,unit_name in zip(
            axes[:2],("center_max_step_v","shape_pre_post"),
            ("强事件中心","避开事件后的周期形状"),("最大相邻跳变 (V)","前后归一化波形距离")):
        q=event_summary.pivot(index="event_file",columns="condition",values=field)
        for row in q[["historical_pseudo","strong_event"]].to_numpy():
            ax.plot([0,1],row,"o-",color="#294f6b",lw=.8,alpha=.65)
        ax.set(xticks=(0,1),xticklabels=("历史背景伪事件","TC1盐水15 kV"),title=title,ylabel=unit_name)
    axes[0].set_yscale("log")
    ax=axes[2]
    g=pump_pairs.groupby(["day","state","record"])[["stop","run"]].median().reset_index()
    for k,((day,state),q) in enumerate(g.groupby(["day","state"])):
        for a,b in q[["stop","run"]].to_numpy():
            ax.plot([k-.15,k+.15],[a,b],color="#5b6977",alpha=.45,lw=.75)
        ax.scatter(np.full(len(q),k-.15),q.stop,color="#31748e",s=21,
                   label="STOP" if k==0 else None)
        ax.scatter(np.full(len(q),k+.15),q.run,color="#b45f43",s=21,
                   label="RUN" if k==0 else None)
    g=g.groupby(["day","state"]).size()
    ax.set(xticks=range(len(g)),xticklabels=[f"{day} {state[-2:]}" for day,state in g.index],
           title="稳定运行的周期形状",ylabel="相对停止模板的距离")
    ax.legend()
    for ax in axes:
        ax.grid(axis="y",alpha=.2)
    fig.savefig(OUT/"periodic_response_evidence.png",dpi=155)
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    p=pump()
    p.to_csv(OUT/"pump_shape_pairs.csv",index=False,encoding="utf-8-sig")
    v=tank()
    v.to_csv(OUT/"tank_event_windows.csv",index=False,encoding="utf-8-sig")
    cols=["center_max_step_v","shape_before","shape_after","shape_pre_post","freq_shift_hz",
          "dc_shift_mv","periodic_rms_shift_db"]
    q=v.groupby(["condition","file","event_file"])[cols].median().reset_index()
    q.to_csv(OUT/"tank_event_file_summary.csv",index=False,encoding="utf-8-sig")
    plot(p,q)
    print(p.groupby(["day","state"])[["stop","run","delta"]].agg(["size","median"]).round(5).to_string())
    print(q.groupby("condition")[cols].agg(["size","median"]).round(5).to_string())


if __name__=="__main__":
    main()
