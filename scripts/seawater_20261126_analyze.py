"""Analyze target-labeled saltwater records without assuming command timestamps."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import signal
from scipy.ndimage import median_filter

from seawater_20261126_extract import RAW, OUT, NARROW, LOW_BANDS
from shape_plots import plt

COLORS = ["#186882", "#ad5e39", "#578148", "#76578d"]
FEATURES = ["dc", "rms", "lo", "hi", "step", "4k", "42k", *[f"{a}:{b}" for a,b in LOW_BANDS]]


def save(name,data):
    (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")


def periodic_scan(series):
    """Learn the 10 s template phase, then preserve phase and direction in held data."""
    n = len(series)
    cut = n//2
    if cut<36:
        return None
    k = series.shape[1]
    ranges = np.diff(series[:cut],axis=0)
    scale = np.maximum(np.median(abs(ranges),axis=0)*1.4826,1e-20)
    best = np.zeros(k)
    stage = None
    train = np.zeros(k)
    results = np.zeros((5,k))
    slope = np.arange(10)-4.5
    for phase in range(10):
        starts = np.arange(phase,n-9,10)
        y = series[starts[:,None]+np.arange(10)]
        centered = y-np.einsum('ijk,j->ik',y,slope)[:,None,:]*slope[None,:,None]/np.sum(slope**2)
        contrast = np.median(centered[:,1:4],axis=1)-np.median(centered[:,6:9],axis=1)
        fit,tst = contrast[starts+10<=cut],contrast[starts>=cut]
        if len(fit)<3 or len(tst)<3:
            continue
        med = np.median(fit,axis=0)
        s = abs(med)/np.maximum(scale,np.median(abs(fit-med),axis=0)*1.4826)
        s *= np.mean(np.sign(fit)==np.sign(med),axis=0)
        hit = s>best
        best[hit] = s[hit]
        train[hit] = med[hit]
        results[:,hit] = np.stack([np.full(k,phase),np.median(tst,axis=0),
                                    np.sum(np.sign(tst)==np.sign(med),axis=0),
                                    np.full(k,len(tst)),scale])[:,hit]
        stage = True
    return (best,train,results) if stage else None


def read_smu():
    entries=[]
    for f in sorted(RAW.rglob("*.csv")):
        df=pd.read_csv(f).dropna(subset=["CH1 Time","CH1 Current","CH1 Voltage"])
        t=df["CH1 Time"].to_numpy()
        current=df["CH1 Current"].to_numpy()*1e12
        if not np.all(np.diff(t)>0):
            raise ValueError(f"Nonmonotonic source-meter data: {f}")
        delta=np.median(np.diff(t))
        fast=delta<.02
        centered=current-median_filter(current,size=int(15/delta)//2*2+1)
        lo=np.arange(.035,.5,.001)
        slow_spec=signal.lombscargle(t,centered,2*np.pi*lo,normalize=True)
        at10=float(slow_spec[np.argmin(abs(lo-.1))])
        row=dict(file=str(f),name=f.name,distance=.1 if "0.1m" in f.parent.name else 1.1,
                 blank="空白" in f.name,n=len(t),sample_median_s=float(delta),duration_s=float(t[-1]-t[0]),
                 current_median_pa=float(np.median(current)),bias_median_v=float(df["CH1 Voltage"].median()),
                 i_05_95_pa=np.percentile(current,[5,95]).tolist(),current_std_pa=float(np.std(current)),
                 first10_pa=float(np.median(current[t<t[0]+10])),last10_pa=float(np.median(current[t>=t[-1]-10])),
                 normalized_periodogram_at_0p1=at10)
        if fast:
            freq=np.arange(49.6,50.4,.001)
            p=signal.lombscargle(t,centered,2*np.pi*freq,normalize=True)
            i=int(np.argmax(p))
            f0=float(freq[i]); amp=[]
            for a in np.arange(0,t[-1]-4.99,5):
                use=(t>=a)&(t<a+5)
                w=2*np.pi*f0*t[use]
                coef=np.linalg.lstsq(np.column_stack([np.ones(use.sum()),np.sin(w),np.cos(w)]),current[use],rcond=None)[0]
                amp.append(float(np.hypot(*coef[1:])))
            row.update(fitted50_hz=f0,fitted50_score=float(p[i]),fitted50_amplitude_in_5s_pa=amp)
        entries.append((row,t,current))
    save("smu_summary.json",[r for r,_,_ in entries])
    return entries


def load_all():
    data=[]
    for path in sorted((OUT/"cache").glob("*.json")):
        m=json.loads(path.read_text("utf-8"))
        with np.load(path.with_suffix(".npz")) as z:
            tr,spec,centers=[z[k] for k in ("traces","spec","centers")]
        # A narrow working range or a special channel is not automatically a broken channel.
        flat=np.percentile(tr[:,:,1],95,axis=0)<1e-6
        rail=np.maximum(tr[:,:,3],-tr[:,:,2]).max(axis=0)>=9.9
        hard_bad=flat|rail
        q=dict(meta=m,tr=tr,spec=spec,centers=centers,bad=hard_bad)
        data.append(q)
    return data


def pair(q,data):
    eligible=[d for d in data if d["meta"]["blank"] and all(d["meta"][k]==q["meta"][k]
                            for k in ("device","distance","angle"))]
    if len(eligible)>1:
        raise ValueError("Unexpected duplicate blanks")
    return eligible[0] if eligible else None


def analyze_tdms(data):
    table=[]; top=[]; hist=[]
    for q in data:
        m,tr,spec=q["meta"],q["tr"],q["spec"]
        n=len(spec)
        blocks=tr[:n*10].reshape(n,10,12,len(FEATURES))
        mean=blocks[:,:,:,0].mean(1)
        full=np.sqrt(np.mean(blocks[:,:,:,1]**2,axis=1)+blocks[:,:,:,0].var(1))
        bp=blocks[:,:,:,5:].mean(1)
        rich=np.concatenate([mean[:,:,None],20*np.log10(np.maximum(full,1e-15))[:,:,None],
                             10*np.log10(np.maximum(bp,1e-30)),
                             10*np.log10(np.maximum(spec,1e-30))],axis=2)
        names=["dc_V","rms_dBV",*FEATURES[5:],*[f"{int(f)}Hz_bin" for f in q["centers"]]]
        q.update(mean=mean,wide=full,bp=bp)
        ref=pair(q,data) if not m["blank"] else None
        status=periodic_scan(rich.reshape(n,-1)) if not m["blank"] else None
        if status:
            score,train,res=status
            idx=np.arange(len(score))
            idx=idx[~q["bad"][idx//len(names)]]
            rank=idx[np.argsort(score[idx])[::-1]]
            pool=sorted(set(rank[:30]) | {j*len(names)+i for j in range(12) for i in range(4)})
            for i in pool:
                phase,delta,agree,cycles,natural=res[:,i]
                if not score[i]:
                    continue
                top.append(dict(tag=m["tag"], ch=int(i//len(names)+1), feature=names[i%len(names)],
                                rank_train=int(np.flatnonzero(rank==i)[0]+1) if i in rank else None,
                                phase_s=int(phase),train=float(train[i]),held=float(delta),
                                correct_sign_cycles=int(agree),held_cycles=int(cycles),
                                scale=float(natural),train_score=float(score[i])))
        for j in range(12):
            t=tr[:,j]
            rr=t[:,1]
            pair_dc=float(np.median(ref["tr"][:100,j,0])) if ref else None
            narrow_ref=np.median(ref["tr"][:100,j,5:],axis=0) if ref else None
            hist.append(dict(tag=m["tag"],device=m["device"],blank=m["blank"],angle=m["angle"],distance=m["distance"],
                             ch=j+1,hard_bad=bool(q["bad"][j]),same_values=m["quality"][j]["longest_equal_points"],
                             dc_v=float(np.median(t[:,0])),dc_span_05_95_v=float(np.ptp(np.percentile(t[:,0],[5,95]))),
                             rms_mv=float(np.median(rr)*1e3),rms_95_mv=float(np.percentile(rr,95)*1e3),
                             max_delta_v=float(t[:,4].max()),max_delta_s=float((np.argmax(t[:,4])+.5)*.1),
                             band_median_uv=(np.sqrt(np.median(t[:,5:],axis=0))*1e6).tolist(),
                             delta_median_dc_uv=(float((np.median(t[:,0])-pair_dc)*1e6) if ref else None),
                             matched_blank_band_uv=(np.sqrt(narrow_ref)*1e6).tolist() if ref else None))
        table.append(dict(tag=m["tag"],label=m["angle_label"],device=m["device"],blank=m["blank"],
                          distance=m["distance"],duration=float(m["duration"]),available=int((~q["bad"]).sum()),
                          paired_blank=ref["meta"]["tag"] if ref else None))
    save("tdms_summary.json",table)
    save("tdms_channel_metrics.json",hist)
    save("tdms_10s_exploratory.json",top)


def draw_smu(entries):
    fig,axes=plt.subplots(2,1,figsize=(12,7.4),layout="constrained")
    near=axes[0]; far=axes[1]
    for i,(r,t,x) in enumerate(entries):
        a=near if r["distance"]==.1 else far
        which="空白" if r["blank"] else "24 V 目录记录" if a is near else r["name"].rsplit(".",1)[0]
        a.plot(t,x,color=COLORS[i%len(COLORS)],label=which,lw=.8,alpha=.8)
        if a is near:
            a.plot(t,median_filter(x,23),color=COLORS[i%len(COLORS)],lw=1.5)
    for a,title in zip(axes,("0.1 m / β0：源表电流与同配置空白", "1.1 m / β0：三份源表记录，采样率并不相同")):
        a.set(title=title,xlabel="文件内时间（s）",ylabel="源表读出电流（pA）")
        a.grid(alpha=.18); a.legend(loc="best")
    fig.suptitle("海水环境水桶 · TC1 单通道源表",fontweight="bold",fontsize=16)
    fig.savefig(OUT/"smu_current.png",dpi=160)
    plt.close(fig)


def draw_tdms(data):
    for dev in ("TC1","TC2"):
        choose=[q for q in data if q["meta"]["device"]==dev and not q["meta"]["blank"]]
        choose.sort(key=lambda q:(-q["meta"]["distance"],q["meta"]["angle"]))
        if not choose:
            continue
        fig,axes=plt.subplots(3,len(choose),figsize=(4.9*len(choose),7.2),sharex="col",layout="constrained",squeeze=False)
        for i,q in enumerate(choose):
            m=q["meta"]; tr=q["tr"]; t=(np.arange(len(tr))+.5)*.1
            ref=pair(q,data)
            if ref:
                r=ref["tr"][:100]
            else:
                r=tr[:100]
            show=[2,6,8,11]
            for j,col in zip(show,COLORS):
                if q["bad"][j-1]:
                    continue
                c=tr[:,j-1];r0=r[:,j-1]
                axes[0,i].plot(t,(c[:,0]-np.median(r0[:,0]))*1e3,color=col,lw=.7,label=f"CH{j}")
                axes[1,i].plot(t,c[:,1]*1e3,color=col,lw=.65)
                axes[2,i].plot(t,np.sqrt(c[:,6])*1e6,color=col,lw=.7)
                if ref:
                    axes[1,i].axhline(np.median(r0[:,1])*1e3,color=col,lw=.55,ls=":")
                    axes[2,i].axhline(np.sqrt(np.median(r0[:,6]))*1e6,color=col,lw=.55,ls=":")
            axes[0,i].set_title(f"{m['distance']} m / β{m['angle']}  |  {m['tag'][-6:]}",loc="left")
            axes[0,i].legend(ncol=2,fontsize=8)
            axes[2,i].set_xlabel("文件内时间（s）")
            for a in axes[:,i]:a.grid(alpha=.18)
            axes[1,i].set_yscale("log");axes[2,i].set_yscale("log")
        for a,l in zip(axes[:,0],["电压均值相对参考（mV）","0.1 s 宽带 RMS（mV）","42.23 kHz 附近 RMS（µV）"]):
            a.set_ylabel(l)
        fig.suptitle(f"海水环境水桶 · {dev} 目标目录记录（无开关时标）\n有独立空白时以其前 10 s 为参考（虚点线）；无空白用本文件前 10 s 作电压参考",fontsize=14)
        fig.savefig(OUT/f"{dev.lower()}_tdms_overview.png",dpi=148)
        plt.close(fig)


def main():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,
                         "axes.spines.top":False,"axes.spines.right":False})
    OUT.mkdir(parents=True,exist_ok=True)
    entries=read_smu()
    draw_smu(entries)
    data=load_all()
    if data:
        analyze_tdms(data)
        draw_tdms(data)
    print(f"Analyzed {len(entries)} SMU files and {len(data)} TDMS files.",flush=True)


if __name__=="__main__":
    main()
