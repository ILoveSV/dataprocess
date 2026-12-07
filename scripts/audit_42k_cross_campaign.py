"""Check 42.23 kHz line specificity with and without broadband artifacts."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft

from haishi_20261125_battery_compare import NOMINAL, fit_ch8_dc
from haishi_20261125_battery_narrowband import DEST, FS, SIZE, WINDOW, NORM, LOCAL
from sea_angle_20261130_extract import OUT as NOV30
from shape_plots import plt

OUT = DEST.parent/"audit_42k_cross_campaign"
F = np.arange(LOCAL.start,LOCAL.stop)*10
TARGET = (F>=42200)&(F<=42260)
SIDE = ((F>=41950)&(F<=42150))|((F>=42310)&(F<=42510))


def slots(dc, device, blank):
    t = (np.arange(len(dc))+.5)/10
    ref = fit_ch8_dc(t,dc[:,7]) if device=="TC2" and not blank else None
    return [np.flatnonzero((t-.05>=a-1e-9)&(t+.05<=b+1e-9))
            for a,b in (ref[3] if ref else NOMINAL)]


def extract30(r):
    path = OUT/"cache"/(r.tag+".npz")
    if path.is_file():
        return
    with np.load(NOV30/"cache"/(r.tag+".npz")) as z:
        dc, rms = z["dc"], z["rms"]/1000
    indices=np.concatenate(slots(dc,r.device,r.blank))
    with TdmsFile.open(r.path) as td:
        cs=td.groups()[0].channels()
        spec, peaks = [],[]
        for c in cs:
            a,b=int(indices.min()),int(indices.max())+1
            x=c[a*SIZE:b*SIZE].reshape(-1,SIZE)[indices-a]
            x-=x.mean(axis=1,keepdims=True)
            peaks.append(np.max(abs(x),axis=1))
            spec.append((abs(fft.rfft(x*WINDOW,axis=1)[:,LOCAL])**2*NORM).astype("f4"))
    np.savez_compressed(path, indices=indices, spec=np.stack(spec,axis=1),peaks=np.stack(peaks,axis=1))


def db(a,b):
    return 10*np.log10(np.maximum(a,1e-30)/np.maximum(b,1e-30))


def evaluate(meta,p,groups,bad,method):
    rows=[]
    for c in range(12):
        for clean in (False,True):
            masks=[i[~bad[i,c]] if clean else i for i in groups]
            count=min(map(len,masks))
            row=dict(**meta,mask=method,channel=c+1,clean=clean,n_pre=len(masks[0]),
                     n_mid=len(masks[1]),n_post=len(masks[2]),assessed=count>=6)
            if count>=6:
                s=np.stack([np.mean(p[i,c],axis=0) for i in masks])
                target=s[:,TARGET].sum(1)
                side=np.median(s[:,SIDE],axis=1)*TARGET.sum()
                dg=db(target[1],max(target[0],target[2]))
                sg=db(side[1],max(side[0],side[2]))
                line=db(target[1],side[1])
                peak=F[TARGET][np.argmax(s[1,TARGET])]
                dominant_peak=F[np.argmax(s[1])]
                robust=np.stack([np.median(p[i,c],axis=0) for i in masks])
                rt=robust[:,TARGET].sum(1)
                rs=np.median(robust[:,SIDE],axis=1)*TARGET.sum()
                rg=db(rt[1],max(rt[0],rt[2]))
                rsg=db(rs[1],max(rs[0],rs[2]))
                re=db(rt[1],rs[1])
                row.update(pre_uV=np.sqrt(target[0])*1e6,mid_uV=np.sqrt(target[1])*1e6,
                           post_uV=np.sqrt(target[2])*1e6,target_db=dg,side_db=sg,excess_db=line,
                           target_peak_hz=peak,dominant_peak_hz=dominant_peak,
                           robust_target_db=rg,robust_side_db=rsg,robust_excess_db=re,
                           robust_peak_hz=F[TARGET][np.argmax(robust[1,TARGET])],
                           robust_pre_uV=np.sqrt(rt[0])*1e6,robust_mid_uV=np.sqrt(rt[1])*1e6,
                           robust_post_uV=np.sqrt(rt[2])*1e6,
                           robust_candidate=bool(rg>=4 and rsg<3 and re>=6 and rg-rsg>=3),
                           candidate=bool(dg>=4 and sg<3 and line>=6 and dg-sg>=3),
                           line_present=bool(line>=6))
            rows.append(row)
    return rows


def main():
    (OUT/"cache").mkdir(exist_ok=True,parents=True)
    rr=pd.read_csv(NOV30/"inventory_qc.csv")
    rr=rr[(rr.distance==1.6)&rr.error.isna()]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i,_ in enumerate(pool.map(extract30,rr.itertuples()),1):
            if i%20==0:
                print("11.30 FFT",i,flush=True)
    rows=[]
    for r in rr.itertuples():
        with np.load(NOV30/"cache"/(r.tag+".npz")) as z:
            g=slots(z["dc"],r.device,r.blank)
        with np.load(OUT/"cache"/(r.tag+".npz")) as z:
            p=z["spec"]
            peaks=z["peaks"]
        local=np.split(np.arange(sum(map(len,g))),np.cumsum(list(map(len,g)))[:-1])
        # Whole-window rejection preserves the original 10 Hz binning.
        rows.extend(evaluate(dict(day="11.30",tag=r.tag,device=r.device,blank=r.blank,
                                  group=f"{r.beta:.0f}deg"),p,local,peaks>.25,"raw_peak_250mV"))
    for r in json.loads((DEST/"inventory.json").read_text("utf8")):
        with np.load(DEST/"cache"/(r["tag"]+".npz")) as z:
            p,dc,rms=z["local"],z["dc"],z["rms"]
        groups=slots(dc*1000,r["device"],r["background"])
        bad=rms>np.maximum(.025,3*np.median(rms[groups[0]],axis=0))
        rows.extend(evaluate(dict(day="11.25",tag=r["tag"],device=r["device"],blank=r["background"],
                                  group=r["condition"]),p,groups,bad,"cached_rms_proxy"))
    d=pd.DataFrame(rows)
    d.to_csv(OUT/"per_file_channel.csv",index=False,encoding="utf-8-sig")
    d["candidate"]=d["candidate"].eq(True)
    d["line_present"]=d["line_present"].eq(True)
    tab=d.groupby(["day","device","blank","clean","channel"])[["assessed","candidate","line_present"]].sum()
    tab.to_csv(OUT/"counts_by_channel.csv",encoding="utf-8-sig")
    print(tab.to_string())
    print("11.30 clean candidates:")
    print(d[(d.day=="11.30")&d.clean&d.candidate][["device","group","channel","target_db","side_db","excess_db","target_peak_hz"]].round(2).to_string(index=False))
    plot_summary(d)


def plot_summary(d):
    clean=d[d.clean & d.assessed & ~d.blank]
    low=(clean.day=="11.25") & clean.group.str.contains("8v",case=False) & clean.group.str.contains("1.6m",regex=False)
    a=clean[low].groupby(["device","channel"]).candidate.sum().unstack().reindex(columns=range(1,13))
    fig,axes=plt.subplots(2,2,figsize=(13,7),layout="constrained")
    for row,device in enumerate(("TC1","TC2")):
        ax=axes[row,0]
        total=clean[low & (clean.device==device)].tag.nunique()
        ax.bar(range(1,13),a.loc[device],color="#237587")
        ax.set(title=f"{device} | 11.25：8 V、约 1.6 m",ylabel=f"通过窄带筛查的文件数 / {total}",ylim=(0,12),xticks=range(1,13),xlabel="通道")
        ax=axes[row,1]
        v=clean[(clean.day=="11.30") & (clean.device==device)].groupby("channel")[["robust_target_db","robust_side_db"]].median()
        ax.plot(v.index,v.robust_target_db,"o-",color="#a1373d",label="目标带")
        ax.plot(v.index,v.robust_side_db,"s-",color="#446f85",label="邻带")
        ax.axhline(3,ls=":",lw=.8,color="#51626d",label="邻带 <3 dB 筛查条件")
        ax.set(title=f"{device} | 11.30：16 V、1.6 m",ylabel="激励段相对前后段增幅 (dB)",
               ylim=(0,42),xticks=range(1,13),xlabel="通道")
        ax.legend(frameon=False,fontsize=8,loc="upper left")
    fig.suptitle("42.23 kHz 复核：25 日低档有可重复窄带；30 日目标带和邻带一起增强")
    fig.savefig(OUT/"channel_comparison.png",dpi=165)
    plt.close(fig)


if __name__=="__main__":
    main()
