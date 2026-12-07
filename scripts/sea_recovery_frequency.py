"""Test within-event ripple frequency from peak intervals, with file holdout."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.ndimage import uniform_filter1d
from scipy.signal import find_peaks

from fit_sea_recovery_dynamics import OUT, DT, collect


FEATURES={"constant":[], "initial":["A"], "current":["x"],
          "elapsed":["u"], "initial+current":["A","x"], "initial+elapsed":["A","u"]}


def detrend(y, separation):
    if separation=="mean":
        return uniform_filter1d(y,size=19,mode="nearest"),9
    t=np.arange(-12,13)*DT
    phase=2*np.pi*.04307*t
    d=np.column_stack((np.ones(len(t)),t,(t/t[-1])**2,np.sin(phase),np.cos(phase)))
    w=np.linalg.pinv(d)[0]
    return np.convolve(np.pad(y,12,mode="edge"),w[::-1],mode="valid"),12


def ticks(events, lines, separation, stress=False):
    out=[]
    for i,(file,s,depth,y) in enumerate(events):
        if len(y)<65:
            continue
        t=np.arange(len(y))*DT
        if stress:
            r=lines.loc[file]
            # Worst observed scale increased tenfold; vary the added phase by event.
            y=y+10*r.amplitude_uv*1e-6*np.cos(2*np.pi*r.peak_hz*t*1e-6+(i*.618%1)*2*np.pi)
        trend,k=detrend(y,separation)
        v=y-trend
        A=trend[k]
        for sign in (-1,1):
            y1=sign*v[k:-k]
            peak=find_peaks(y1,distance=6,prominence=.035)[0]+k
            peak=peak[(peak>k)&(peak<len(y)-k-1)]
            peak_times=[]
            for j in peak:
                a,b,c=sign*v[j-1:j+2]
                p=np.clip(.5*(a-c)/(a-2*b+c),-.5,.5)
                peak_times.append((j+p)*DT)
            if len(peak_times)<4:
                continue
            p=np.asarray(peak_times)
            period=np.diff(p)
            u=(p[1:]+p[:-1])/2
            # Drop traces with missing turns rather than inventing an interval.
            if np.any((period<16)|(period>34)):
                continue
            for j,(tt,dt) in enumerate(zip(u,period)):
                out.append(dict(file=file,id=i,sign=sign,t_s=s,A=A,u=tt,
                                x=np.interp(tt,t,trend),f=1000/dt,
                                ripple_v=np.std(v[k:-k]),cycle=j))
    return pd.DataFrame(out)


def validate(data):
    rows=[]
    for file,te in data.groupby("file"):
        tr=data[data.file.ne(file)]
        for n,col in FEATURES.items():
            # Equal aggregate weight per selected event and polarity.
            weight=1/tr.groupby(["id","sign"]).id.transform("size").to_numpy()
            def design(d):
                return np.column_stack((np.ones(len(d)),d[col]))
            beta=np.linalg.lstsq(design(tr)*np.sqrt(weight[:,None]),tr.f*np.sqrt(weight),rcond=None)[0]
            result=te[["file","id","sign","cycle","f"]].copy()
            result["pred"]=design(te)@beta
            result["model"]=n
            result["err"]=abs(result.f-result.pred)
            # Difference in integrated phase, anchoring to the first measured turning point.
            result["phase_cycles"]=(result.pred/result.f-1).groupby([te.id,te.sign]).cumsum()
            rows.append(result)
    return pd.concat(rows,ignore_index=True)


def main():
    events=collect()
    ll=pd.read_csv(OUT/"shared_42k_line_projection.csv")
    ll=ll[ll.ch.eq(12)&ll.selection.eq("outside")].set_index("file")
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    for sep,stress in [("projection",False),("mean",False),("projection",True)]:
        d=ticks(events,ll,sep,stress)
        tag=sep+("_stress" if stress else "")
        d.to_csv(OUT/f"recovery_frequency_cycles_{tag}.csv",index=False,encoding="utf-8-sig")
        v=validate(d)
        v.to_csv(OUT/f"recovery_frequency_holdout_{tag}.csv",index=False,encoding="utf-8-sig")
        by=v.groupby(["file","model","id"]).err.median().groupby(level=[0,1]).median().unstack()
        per=d.sort_values("cycle").groupby(["file","id","sign"]).agg(first=("f","first"),last=("f","last"))
        print(tag,len(d),d.id.nunique(),"ripple V",d.ripple_v.median())
        print(by.round(3).to_string())
        print("last minus first kHz:",(per["last"]-per["first"]).groupby("file").median().round(3).to_dict())
        print("crossing positive fraction",((per["last"]-per["first"])>0).mean())
        last=v.groupby(["file","model","id","sign"]).phase_cycles.last().abs()
        print("end phase error cycles",last.groupby("model").median().round(4).to_dict())
        dg=d.groupby(["file","id","sign"])
        core=d[(d.cycle>0)&(d.cycle<dg.cycle.transform("max"))&
               (dg.cycle.transform("size")>=6)].copy()
        vc=validate(core)
        bc=vc.groupby(["file","model","id"]).err.median().groupby(level=[0,1]).median().unstack()
        print("interior holdout",bc.round(3).to_string())
        diff=[]
        for (file,i,sign),q in dg:
            f=q.sort_values("cycle").f.to_numpy()
            if len(f)>=6:
                diff.append(dict(file=file,id=i,sign=sign,edges=f[-1]-f[0],
                                 interior=np.mean(f[-3:-1])-np.mean(f[1:3])))
        diff=pd.DataFrame(diff)
        diff.to_csv(OUT/f"recovery_frequency_edge_check_{tag}.csv",index=False,encoding="utf-8-sig")
        vc.to_csv(OUT/f"recovery_frequency_core_holdout_{tag}.csv",index=False,encoding="utf-8-sig")
        if tag!="projection":
            continue
        fig,axs=plt.subplots(1,3,figsize=(13.1,4.1),layout="constrained")
        p=d.copy()
        p["initial"]=pd.cut(p.A,[0,4,6,8,20],labels=["<4 V","4–6 V","6–8 V",">8 V"])
        p["current"]=np.floor(p.x)+.5
        for name,g in p.groupby("initial",observed=True):
            q=g.groupby("current").f.agg(["size","median"]).query("size>=40")
            axs[0].plot(q.index,q["median"],"o-",label=name)
        axs[0].axhline(42.23,color=".5",ls=":",lw=.8)
        axs[0].set(xlabel="当前深度 (V)",ylabel="相邻同向峰估计频率 (kHz)",title="同深度下比较不同事件")
        axs[0].legend(fontsize=8,title="起始深度")
        order=list(FEATURES)
        for _,r in bc.iterrows():
            axs[1].plot(range(len(order)),r[order],".-",alpha=.57)
        axs[1].set(xticks=range(len(order)),xticklabels=["固定","初始","当前","时间","初始＋当前","初始＋时间"],
                   ylabel="留出频率绝对误差 (kHz)",title="五条整记录留出 · 内部周期")
        axs[1].tick_params(axis="x",labelrotation=18)
        for _,r in diff.groupby("file")[["edges","interior"]].median().iterrows():
            axs[2].plot([0,1],r,"o-",alpha=.63)
        axs[2].axhline(0,color=".5",ls=":",lw=.8)
        axs[2].set(xticks=[0,1],xticklabels=["首尾各一周期","去两端后 · 内部早晚对比"],
                   ylabel="后期 − 早期 (kHz)",title="频率变化对事件边缘敏感")
        for a in axs:
            a.grid(alpha=.14)
        fig.savefig(OUT/"recovery_frequency_state.png",dpi=165)


if __name__=="__main__":
    main()
