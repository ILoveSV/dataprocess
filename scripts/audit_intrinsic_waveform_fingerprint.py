"""Audit native periodic waveform identity, drift and pump state separately."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft, signal
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from background_period_inventory import OUT as INVENTORY, CACHE, FS
from channel_frequency_fingerprint import anonymous, reference
from shape_plots import plt


DEST = INVENTORY.parent/"intrinsic_waveform_fingerprint"
ORDERS = np.arange(1,17)
CHANNELS = (1,2,3,4,5,6,7,9,10,12)


def coefficients(x,f):
    w = signal.windows.hann(len(x),sym=False)
    z = (x-x.mean())*w
    step = np.exp(-2j*np.pi*f/FS)
    c = (2/w.sum())*signal.czt(z,m=len(ORDERS),w=step,a=step.conjugate())
    # Retain the phase relationships among harmonics; discard the arbitrary start phase.
    c *= np.exp(-1j*ORDERS*np.angle(c[0]))
    return c


def unit(c):
    c = np.asarray(c)
    return c/np.linalg.norm(c,axis=-1,keepdims=True)


def complex_dist(x,y):
    both = lambda a: np.column_stack((a.real,a.imag))
    return cdist(both(x),both(y))


def cached_backgrounds(d):
    bank, pairs = {},[]
    for key,rows in d.groupby("record"):
        with np.load(CACHE/f"{key}.npz") as z:
            raw = z["example"].astype(float)
        for r in rows.itertuples():
            x = raw[:,r.ch-1]
            a,b = np.array_split(x,2)
            left,right = [coefficients(s,r.hz) for s in (a,b)]
            whole = coefficients(x,r.hz)
            if np.isfinite(whole).all() and np.linalg.norm(whole)>0:
                bank[key,r.ch] = unit(whole)
                pairs.append(dict(record=key,day=r.day,cohort=r.cohort,ch=r.ch,
                                  within_snippet_distance=np.linalg.norm(unit(left)-unit(right))))
    return bank,pd.DataFrame(pairs)


def template_for(train,bank,ch):
    by_day = []
    for _,g in train[train.ch==ch].groupby("day"):
        by_day.append(np.mean([bank[r.record,r.ch] for r in g.itertuples()],axis=0))
    return unit(np.mean(by_day,axis=0))


def match(d,bank):
    rows=[]
    for key,g in d.groupby("record"):
        info=g.iloc[0]
        cohort = info.detector
        train=d[(d.cohort==cohort)&(d.day!=info.day)]
        ref=reference(train)
        q=g.set_index("ch").hz.sort_index()
        ids=q.index.to_numpy(); targets=ref.index.to_numpy()
        u=np.stack([bank[key,ch] for ch in ids]); v=np.stack([template_for(train,bank,ch) for ch in targets])
        s,i,j=anonymous(q.to_numpy(),ref.to_numpy())
        freq_map=dict(zip(ids[i],targets[j]))
        shape=complex_dist(u,v)
        si,sj=linear_sum_assignment(shape)
        shape_map=dict(zip(ids[si],targets[sj]))
        df=np.abs(np.log(q.to_numpy()[:,None]/ref.to_numpy()[None,:]/s))
        ci,cj=linear_sum_assignment(df/.002+shape/.1)
        joint_map=dict(zip(ids[ci],targets[cj]))
        for k,ch in enumerate(ids):
            own=np.flatnonzero(targets==ch)
            rows.append(dict(record=key,day=info.day,cohort=info.cohort,ch=ch,
                             frequency=freq_map.get(ch,0),shape=shape_map.get(ch,0),joint=joint_map.get(ch,0),
                             own_shape_distance=shape[k,own[0]] if len(own) else np.nan,
                             nearest_other_shape_distance=np.min(shape[k,targets!=ch])))
    return pd.DataFrame(rows)


def center_frequency(x,anchor):
    y = (x-x.mean())*signal.windows.hann(len(x),sym=False)
    n = fft.next_fast_len(8*len(x))
    p = abs(fft.rfft(y,n=n))**2
    df=FS/n
    a,b = round((anchor-150)/df),round((anchor+150)/df)
    k=a+int(np.argmax(p[a:b+1]))
    z=np.log(np.maximum(p[k-1:k+2],1e-200))
    return (k+.5*(z[0]-z[2])/(z[0]-2*z[1]+z[2]))*df


def pump_probe(d):
    from narrowband_transfer_pump import labels
    root=Path("D:/Lab/raw/raw")
    rows=[]
    for day in ("11.11","11.12"):
        date="202611"+day[-2:]
        for path in sorted((root/day).rglob("*.tdms")):
            key=path.name[:14]
            case=path.parent.name
            if case.startswith("back"):
                continue
            source=d[d.record.eq(key+"_stop10")].set_index("ch")
            if source.empty:
                continue
            with TdmsFile.open(path) as td:
                g,=td.groups(); chs=g.channels()
                assert len(chs)==12 and not td.file_status.incomplete_final_segment
                for ch in CHANNELS:
                    if ch not in source.index:
                        continue
                    trace=chs[ch-1]; dur=len(trace)/FS
                    assert np.isclose(trace.properties["wf_increment"]*FS,1)
                    _,intervals=labels(case,date,np.array([]),dur)
                    anchor=float(source.at[ch,"hz"])
                    values=[]
                    for a,b,state in intervals:
                        b=min(b,dur)
                        if b-a<5:
                            continue
                        for t in np.linspace(a+2,b-2,3):
                            k=round(t*FS)
                            x=trace[k:k+FS//10]
                            if len(x)!=FS//10 or not np.isfinite(x).all():
                                continue
                            f=center_frequency(x,anchor)
                            c=coefficients(x,f)
                            closure=np.linalg.norm(unit(coefficients(x[:len(x)//2],f))-unit(coefficients(x[len(x)//2:],f)))
                            if closure > .20 or abs(f-anchor)>140:
                                continue
                            values.append((state,f,c,t))
                    stop=[(f,c,t) for s,f,c,t in values if s=="STOP"]
                    if len(stop)<2:
                        continue
                    base=np.sum([c for _,c,_ in stop],axis=0)
                    for state,f,c,t in values:
                        # STOP windows are compared with other windows, not themselves.
                        ref = unit(base-c if state=="STOP" else base)
                        rows.append(dict(record=key,day=day,case=case,ch=ch,state=state,time_s=t,hz=f,
                                         template_rms_mv=np.linalg.norm(c)/np.sqrt(2)*1e3,
                                         distance=np.linalg.norm(unit(c)-ref)))
            print(key,flush=True)
    return pd.DataFrame(rows)


def plot(matches,pairs,pump):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(1,3,figsize=(15,4.8),layout="constrained")
    names=["TC1","TC2","TC2 early"]
    for i,(m,title,color) in enumerate([( "frequency","相对基频","#177482"),
                                        ("shape","形状","#a45d42"),("joint","基频与形状","#695392")]):
        scores=[(g[m]==g.ch).mean()*100 for n in names for g in [matches[matches.cohort==n]]]
        p=ax[0].bar(np.arange(3)+(i-1)*.24,scores,width=.23,label=title,color=color)
        ax[0].bar_label(p,fmt="%.0f",fontsize=8,padding=1)
    ax[0].set(title="跨日留出｜匿名通道匹配",ylabel="正确通道（%）",xticks=range(3),
              xticklabels=["TC1","TC2 后期","TC2 5 月"],ylim=(0,119))
    ax[0].legend(loc="upper center",ncol=3,frameon=False,fontsize=8)
    for i,n in enumerate(names[:2]):
        d=matches[matches.cohort==n]; q=pairs[pairs.cohort==n]
        ax[1].boxplot([q.within_snippet_distance,d.own_shape_distance.dropna(),d.nearest_other_shape_distance],
                      positions=[j+i*.29 for j in (1,2,3)],widths=.24,showfliers=False,
                      boxprops={"color":("#177482","#a45d42")[i]},medianprops={"color":("#177482","#a45d42")[i]})
    ax[1].set(title="形状差｜蓝 TC1，橙 TC2 后期",ylabel="归一化单周期距离",
              xticks=[1.15,2.15,3.15],xticklabels=["同片段两半","同道跨日","最近的别道"])
    if len(pump):
        met=pump.groupby(["record","ch","state"]).distance.median().reset_index()
        states=("STOP","RUN30","RUN50")
        ax[2].boxplot([met.loc[met.state.eq(x),"distance"] for x in states],showfliers=False)
        ax[2].set(title="11.11/12 水泵｜不同工况对本文件停机模板",ylabel="归一化单周期距离",
                  xticks=range(1,4),xticklabels=["停机","30 Hz","50 Hz"])
    for p in ax:p.grid(axis="y",alpha=.18)
    fig.suptitle("基础周期波形：短时重复性、跨日通道区分与工况对照",fontsize=15)
    fig.savefig(DEST/"waveform_fingerprint_audit.png",dpi=165)
    plt.close(fig)


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    data = pd.read_csv(INVENTORY/"per_record_fundamentals.csv")
    d=data[data.verified].rename(columns={"key":"record","frequency_hz":"hz"}).copy()
    d["cohort"] = np.where((d.detector=="TC2")&(d.day=="2026-05-12"),"TC2 early",d.detector)
    bank,pairs=cached_backgrounds(d)
    tests=match(d,bank)
    tests.to_csv(DEST/"held_day_matches.csv",index=False,encoding="utf-8-sig")
    pairs.to_csv(DEST/"within_excerpt.csv",index=False,encoding="utf-8-sig")
    pump=pump_probe(d)
    pump.to_csv(DEST/"pump_shape_probe.csv",index=False,encoding="utf-8-sig")
    plot(tests,pairs,pump)
    for n,g in tests.groupby("cohort"):
        print(n,len(g),[(m,int((g[m]==g.ch).sum())) for m in ("frequency","shape","joint")],flush=True)
        for col,seq in [("local",pairs[pairs.cohort==n].within_snippet_distance),
                        ("same",g.own_shape_distance),("nearest other",g.nearest_other_shape_distance)]:
            print(col,seq.quantile([.1,.5,.9]).round(4).to_list(),flush=True)
    print(pump.groupby("state").agg(n=("distance","size"),dist=("distance","median")).to_string(),flush=True)


if __name__=="__main__":
    main()
