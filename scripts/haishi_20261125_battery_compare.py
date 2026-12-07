"""Compare the frozen 42.23 kHz feature to neighboring bands and blank controls."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import signal

from haishi_20261125_battery_narrowband import DEST, FS
from shape_plots import plt


TARGET = (42200,42260)
NOMINAL = ((1,2.8),(5.5,7.7),(10.5,12.3))
ORDINARY = np.array([0,1,2,3,4,5,6,8,9,10,11])
EPS = 1e-25


def fit_ch8_dc(t,voltage):
    # Fit only the low-frequency voltage of the reference channel, never the target band.
    starts = np.arange(2.3,6.9,.1)
    lengths = np.arange(4.25,5.81,.1)
    best = None
    for a in starts:
        for length in lengths:
            b = a+length
            slots = [(max(.6,a-2.8),a-.65),(a+.65,b-.65),(b+.65,min(t[-1],b+3.2))]
            masks = [(t>=lo)&(t<=hi) for lo,hi in slots]
            if min(m.sum() for m in masks)<8:
                continue
            q = [np.median(voltage[m]) for m in masks]
            drop = min(q[0]-q[1],q[2]-q[1])
            near_a = ((t>=a-.45)&(t<a-.1),(t>a+.1)&(t<=a+.45))
            near_b = ((t>=b-.45)&(t<b-.1),(t>b+.1)&(t<=b+.45))
            if not all(np.any(z) for z in (*near_a,*near_b)):
                continue
            fall = np.median(voltage[near_a[0]])-np.median(voltage[near_a[1]])
            rise = np.median(voltage[near_b[1]])-np.median(voltage[near_b[0]])
            score = min(fall,rise,drop)
            if best is None or score>best[0]:
                best = (score,a,b,slots,drop)
    if best is None or best[0]<5 or best[-1]<8:
        return None
    return best


def paired_power(x):
    n=len(x)//2
    return x[:2*n].reshape(n,2,*x.shape[1:]).mean(1)


def balance(t,slots,min_count=3):
    use = [(t-.1>=lo-1e-9)&(t+.1<=hi+1e-9) for lo,hi in slots]
    return use if min(m.sum() for m in use)>=min_count else None


def contrast(r,a,b):
    return 20*np.log10(max(r,EPS)/max(a,b,EPS))


def evaluate(meta):
    with np.load(DEST/"cache"/f'{meta["tag"]}.npz') as z:
        dc = z["dc"]*1e3
        rms = z["rms"]
        f = z["local_hz"]
        spec = paired_power(z["local"])
        wide = z["wide"]
        centers = z["centers_hz"]
    t0 = (np.arange(len(dc))+.5)/10
    t = (np.arange(len(spec))+.5)/5
    pulse = np.max(rms[:,ORDINARY]/np.quantile(rms[:,ORDINARY],.25,axis=0),axis=1)>3
    quiet = paired_power(pulse)==0
    reference = fit_ch8_dc(t0,dc[:,7]) if meta["device"]=="TC2" and not meta["background"] else None
    if reference is None:
        slots = NOMINAL
        switch = (np.nan,np.nan)
    else:
        _,a,b,slots,_ = reference
        switch = a,b
    masks = balance(t,slots)
    if masks is None:
        slots = NOMINAL
        masks = balance(t,slots,min_count=2)
    sig = (f>=TARGET[0])&(f<=TARGET[1])
    side = ((f>=41950)&(f<=42150))|((f>=42310)&(f<=42510))
    x = np.sqrt(spec[:,:,sig].sum(-1))*1e6
    neighbor = np.sqrt(np.median(spec[:,:,side],axis=-1)*sig.sum())*1e6
    series = dict(t=t,t0=t0,dc=dc,quiet=quiet,rms=x,near=neighbor,local=spec,f=f,slots=slots,masks=masks,
                  switch=switch,wide=wide,centers=centers)
    rows = []
    if masks is None:
        return rows,series
    for ch in range(12):
        for clean in (False,True):
            active = [m&quiet if clean else m for m in masks]
            count = min(m.sum() for m in active)
            vals = [np.median(x[m,ch]) if m.any() else np.nan for m in active]
            side_vals = [np.median(neighbor[m,ch]) if m.any() else np.nan for m in active]
            e = contrast(vals[1],vals[0],vals[2])
            side_db = contrast(side_vals[1],side_vals[0],side_vals[2])
            excess = 20*np.log10(vals[1]/side_vals[1])
            peak = int(f[sig][np.argmax(np.mean(spec[active[1],ch][:,sig],axis=0))]) if active[1].any() else 0
            candidate = bool(count>=3 and e>=4 and excess>=6 and side_db<3)
            rows.append(dict(tag=meta["tag"],device=meta["device"],condition=meta["condition"],
                             background=meta["background"],channel=ch+1,clean=clean,
                             reference="CH8_DC" if reference else "nominal_time",switch0_s=switch[0],switch1_s=switch[1],
                             duration_s=meta["duration"],pre_uv=vals[0],mid_uv=vals[1],post_uv=vals[2],
                             enhancement_db=e,side_enhancement_db=side_db,inband_over_side_db=excess,peak_hz=peak,
                             burst_fraction_mid=1-quiet[masks[1]].mean(),n_pre=int(active[0].sum()),
                             n_mid=int(active[1].sum()),n_post=int(active[2].sum()),passes_screen=candidate))
    return rows,series


def other_band_screen(wide,centers):
    rows=[]
    for device,bank in wide.items():
        if len(bank)<3:
            continue
        vals=np.stack([a[1] for a in bank]); med=np.median(vals,axis=0)
        good=(vals>1).sum(0)
        no42=(centers<41700)|(centers>42750)
        for ch in range(12):
            picks=np.flatnonzero(no42 & (good[ch]>=np.ceil(len(bank)*.8)))
            if not len(picks):
                continue
            ix=picks[np.argsort(-med[ch,picks])]
            kept=[]
            for j in ix:
                if all(abs(centers[j]-centers[q])>150 for q in kept):
                    kept.append(j)
                if len(kept)==6:
                    break
            for j in kept:
                rows.append(dict(device=device,channel=ch+1,f_hz=int(centers[j]),median_worst_db=med[ch,j],
                                 positive_above_1db=int(good[ch,j]),files=len(bank)))
    return pd.DataFrame(rows)


def draw(examples):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":9,
                         "axes.spines.top":False,"axes.spines.right":False})
    fig,axes = plt.subplots(3,len(examples),figsize=(15.1,8.5),sharex="col",layout="constrained")
    for col,(label,tag,s) in enumerate(examples):
        t=s["t"]; t0=s["t0"]
        for ax in axes[:,col]:
            lo,hi=s["slots"][1]
            ax.axvspan(lo,hi,color="#609ba5",alpha=.14,lw=0)
            for a in s["switch"]:
                if np.isfinite(a):
                    ax.axvline(a,color="#297482",ls=":",lw=.8)
            ax.grid(axis="y",alpha=.19)
            ax.set_xlim(0,t0[-1]+.05)
        axes[0,col].plot(t0,s["dc"][:,7],color="#524639",lw=1)
        axes[0,col].set(title=f"{label}\n{tag[-6:]}",ylabel="CH8 电平均值（mV）")
        axes[0,col].ticklabel_format(useOffset=False,axis="y")
        axes[1,col].plot(t,s["rms"][:,5],color="#157689",lw=1.2,label="CH6 42.23 kHz 带内")
        axes[1,col].plot(t,s["near"][:,5],color="#af6044",lw=.95,label="CH6 邻带等宽估计")
        axes[1,col].set(ylabel="RMS（µV）",yscale="log")
        axes[1,col].set_ylim(2,2200)
        axes[2,col].plot(t,s["rms"][:,7],color="#675992",lw=1,label="CH8 42.23 kHz 带内")
        for tt,q in zip(t,s["quiet"]):
            if not q:
                axes[2,col].axvspan(tt-.1,tt+.1,color="#bd623f",alpha=.22,lw=0)
        axes[2,col].set(ylabel="RMS（µV）",yscale="log",xlabel="文件内时间（s）",ylim=(2,13000))
    axes[1,0].legend(loc="upper left",frameon=False,fontsize=8)
    axes[2,0].legend(loc="upper left",frameon=False,fontsize=8)
    fig.suptitle("11 月 25 日电池试验｜窄带平台与宽带扰动对照",fontsize=16)
    fig.supxlabel("浅蓝：用于评估的中段；虚线：CH8 电平独立定位的边沿；底排橙色：其他通道宽带 RMS 强扰动窗口。",fontsize=9)
    fig.savefig(DEST/"42k_examples.png",dpi=170)
    plt.close(fig)


def refine_spectra(meta,series):
    lo,a,_=series["slots"]
    assert min(lo[1]-lo[0],a[1]-a[0])>=1
    snippets=[round((s[0]+s[1]-1)*FS/2) for s in (lo,a)]
    with TdmsFile.open(Path(meta["source"])) as td:
        g,=td.groups()
        for ch in (6,8):
            c=g.channels()[ch-1]
            for region,k in zip(("pre","mid"),snippets):
                x=c[k:k+FS]
                assert len(x)==FS
                f,p=signal.welch(x,fs=FS,nperseg=FS//2,noverlap=FS//4,window="hann")
                for name,(low,high) in [("42k",TARGET),("189k",(188920,188980))]:
                    use=(f>=low)&(f<=high)
                    yield dict(tag=meta["tag"],device=meta["device"],condition=meta["condition"],channel=ch,
                               region=region,band=name,start_s=k/FS,peak_hz=f[use][np.argmax(p[use])],
                               rms_uv=np.sqrt(2*p[use].sum())*1e6)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refine",action="store_true",help="Read 1 s original snippets for a 2 Hz frequency cross-check.")
    args=parser.parse_args()
    inventory=json.loads((DEST/"inventory.json").read_text("utf-8"))
    rows,wide_bank,examples,refined=[],{},[],[]
    wanted={"20261125164323":"TC2 · 1.6 m · 8 V", "20261125164338":"TC1 · 1.6 m · 8 V",
            "20261125142357":"TC2 · 1.6 m · 16 V", "20261125163337":"TC2 · 4 m · 8 V"}
    for meta in inventory:
        tag=meta["tag"]
        if not (DEST/"cache"/tag).with_suffix(".json").exists():
            continue
        out,s=evaluate(meta)
        rows.extend(out)
        if tag in wanted:
            examples.append((wanted[tag],tag,s))
        if meta["background"] or "8v" not in meta["condition"].lower() or "4m" in meta["condition"]:
            continue
        if args.refine:
            refined.extend(refine_spectra(meta,s))
        t=(np.arange(len(s["wide"]))+.5)/2
        masks=[(t>=a+.25)&(t<=b-.25) for a,b in s["slots"]]
        if min(m.sum() for m in masks)<2:
            continue
        pre,mid,post=(np.median(s["wide"][m],axis=0)*.01 for m in masks)
        wide_bank.setdefault(meta["device"],[]).append((tag,np.minimum(mid-pre,mid-post)))
        centers=s["centers"]
    table=pd.DataFrame(rows)
    table.to_csv(DEST/"42k_by_file_channel.csv",index=False,encoding="utf-8-sig")
    q=table[table.channel==6].copy()
    q["enough"]=q[["n_pre","n_mid","n_post"]].min(axis=1)>=3
    q=q.groupby(["device","condition","background","clean"]).agg(
        files=("tag","size"), evaluable=("enough","sum"), dc_reference=("reference",lambda x:(x=="CH8_DC").sum()),
        passes=("passes_screen","sum"), pre_uv=("pre_uv","median"),mid_uv=("mid_uv","median"),
        post_uv=("post_uv","median"),db=("enhancement_db","median"),side_db=("side_enhancement_db","median"),
        burst=("burst_fraction_mid","median")).reset_index()
    q.to_csv(DEST/"ch06_by_condition.csv",index=False,encoding="utf-8-sig")
    other_band_screen(wide_bank,centers).to_csv(DEST/"other_bands_8v_1p6m.csv",index=False,encoding="utf-8-sig")
    if args.refine:
        pd.DataFrame(refined).to_csv(DEST/"8v_1p6m_raw_welch_crosscheck.csv",index=False,encoding="utf-8-sig")
    if len(examples)==len(wanted):
        order={tag:i for i,tag in enumerate(wanted)}
        draw(sorted(examples,key=lambda x:order[x[1]]))
    print(q[q.clean].round(2).to_string(index=False),flush=True)


if __name__=="__main__":
    main()
