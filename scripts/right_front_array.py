"""Within-record array contrasts for the 2026-11-25 TC2 right-front rotation."""
import json
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial.distance import pdist, cdist
from scipy.stats import spearmanr
from nptdms import TdmsFile

from haishi_20261125_battery_compare import NOMINAL, TARGET
from haishi_20261125_battery_narrowband import DEST, details
from shape_plots import plt

ROOT = Path("D:/Lab/raw/海试样件/右前方")
OUT = DEST.parent / "right_front_array_20261129"
CH = np.arange(1, 13)
OTHER = CH != 8


def extract():
    old = pd.read_csv(DEST / "42k_by_file_channel.csv")
    old = old[(old.channel == 8) & ~old.clean].set_index("tag")
    rows, files = [], []
    for p in sorted(ROOT.rglob("*.tdms")):
        meta, _ = details(p, ROOT.parent)
        tag = meta["tag"]
        base = DEST / "cache" / tag
        saved = json.loads(base.with_suffix(".json").read_text("utf8"))
        for key in ("tag", "condition", "bytes", "duration", "names", "device", "start_local"):
            assert saved[key] == meta[key], (p, key)
        r = old.loc[int(tag)]
        slots = NOMINAL
        if r.reference == "CH8_DC":
            a, b = r.switch0_s, r.switch1_s
            slots = ((max(.6,a-2.8),a-.65),(a+.65,b-.65),(b+.65,min(meta["duration"]-.1,b+3.2)))
        with np.load(base.with_suffix(".npz")) as z:
            dc, rms = z["dc"]*1000, z["rms"]*1000
            f = z["local_hz"]
            narrow = np.sqrt(z["local"][:,:,(f>=TARGET[0])&(f<=TARGET[1])].sum(-1))*1e6
        t = (np.arange(len(dc))+.5)/10
        masks = [(t-.05>=x-1e-9)&(t+.05<=y+1e-9) for x,y in slots]
        assert min(m.sum() for m in masks)>=8
        pre,mid,post = [np.median(rms[m],axis=0) for m in masks]
        d0,d1,d2 = [np.median(dc[m],axis=0) for m in masks]
        n0,n1,n2 = [np.median(narrow[m],axis=0) for m in masks]
        gain = 20*np.log10(mid/np.maximum(pre,post))
        pattern = gain - np.median(gain[OTHER])
        dist, angle = meta["condition"].split("/")[3:5]
        ctx = dict(tag=tag, distance=float(dist[:-1]), beta=int(angle.split("-")[1].strip("°")),
                   blank=meta["background"], reference=r.reference)
        for i,c in enumerate(CH):
            rows.append(dict(**ctx,ch=c,pre_mV=pre[i],mid_mV=mid[i],post_mV=post[i],
                             gain_db=gain[i],relative_db=pattern[i],dc_step_mV=d1[i]-(d0[i]+d2[i])/2,
                             band_pre_uV=n0[i],band_mid_uV=n1[i],band_post_uV=n2[i],
                             longest_equal=saved["longest_equal_points"][i]))
        # Synchrony of the RMS envelopes, not RF phase or delay.
        period = (t>=slots[0][0]) & (t<=slots[-1][-1])
        cors = spearmanr(rms[period][:,OTHER],axis=0).statistic
        files.append(dict(**ctx,source=str(p),seconds=meta["duration"],edge1=r.switch0_s,edge2=r.switch1_s,
                          median_gain_db=np.median(gain[OTHER]),span_db=np.ptp(gain[OTHER]),
                          envelope_rho=np.median(cors[np.triu_indices(OTHER.sum(),1)]),
                          ch8_drop_mV=min(d0[7],d2[7])-d1[7],
                          n_middle=masks[1].sum()))
    df, ff = pd.DataFrame(rows), pd.DataFrame(files)
    return df, ff


def pattern_check(df, col, channels):
    x = df[df.ch.isin(channels)].pivot(index=["beta","tag"],columns="ch",values=col)
    mat=x.to_numpy()
    if col=="pre_mV":
        mat=20*np.log10(mat)
    mat-=np.median(mat,axis=1,keepdims=True)
    label=x.index.get_level_values(0).to_numpy()
    pred=[]
    for i in range(len(x)):
        ref=np.stack([np.median(mat[(label==b)&(np.arange(len(x))!=i)],axis=0) for b in np.unique(label)])
        pred.append(np.unique(label)[cdist(mat[i:i+1],ref).argmin()])
    d=pdist(mat)/np.sqrt(mat.shape[1])
    within=np.array([label[i]==label[j] for i,j in combinations(range(len(x)),2)])
    print(col,channels,"within/between RMS profile distance dB",np.median(d[within]),np.median(d[~within]),
          "LOO",sum(label==pred),pd.crosstab(label,pred).to_dict())


def draw(near):
    metrics=near.groupby(["beta","ch"])[["gain_db","relative_db"]].median()
    fig, axs=plt.subplots(2,1,figsize=(10.8,5.6),layout="constrained")
    for ax,col,title in zip(axs,["gain_db","relative_db"],["A   Broadband RMS change (dB)", "B   After subtracting each record's median change across non-CH8 channels (dB)"]):
        z=metrics[col].unstack().drop(columns=8)
        lim=np.ceil(np.abs(z.to_numpy()).max())
        im=ax.imshow(z,aspect="auto",cmap="RdBu_r",vmin=-lim,vmax=lim)
        ax.set(xticks=np.arange(z.shape[1]),xticklabels=[f"CH{x}" for x in z.columns],
               yticks=range(len(z)),yticklabels=[f"{x} deg" for x in z.index],ylabel="beta")
        ax.set_title(title,loc="left",fontsize=11)
        for i,line in enumerate(z.to_numpy()):
            for j,v in enumerate(line):
                ax.text(j,i,f"{v:.1f}",ha="center",va="center",fontsize=9,color="white" if abs(v)>lim*.55 else "black")
        fig.colorbar(im,ax=ax,label="dB",shrink=.83)
    fig.suptitle("TC2  |  16 V, 1.6 m  |  median of five files per angle")
    fig.savefig(OUT/"angle_profiles.png",dpi=180)
    plt.close(fig)


def verify_raw(ff):
    audit=[]
    fig,axes=plt.subplots(2,4,figsize=(13.5,6),layout="constrained",sharey="row")
    for col,(beta,group) in enumerate(ff[(ff.distance==1.6)&~ff.blank].groupby("beta")):
        for rep,(_,r) in enumerate(group.sort_values("tag").iterrows()):
            with np.load(DEST/"cache"/(r.tag+".npz")) as z:
                rms=z["rms"]
            t=(np.arange(len(rms))+.5)*.1
            ax=axes[0,col]
            ax.plot(t-r.edge1,rms[:,11]*1000,lw=.8,alpha=.85)
            ins=np.flatnonzero((t>=r.edge1+.7)&(t<=r.edge2-.7))
            with TdmsFile.open(r.source) as td:
                channels=td.groups()[0].channels()
                for c in (1,2,4,12):
                    j=ins[np.argmin(abs(rms[ins,c-1]-np.median(rms[ins,c-1])))]
                    size=round(.1/channels[c-1].properties["wf_increment"])
                    raw=channels[c-1][j*size:(j+1)*size]
                    assert np.isclose(raw.std(),rms[j,c-1],atol=1e-9)
                    audit.append(dict(tag=r.tag,beta=beta,ch=c,t0_s=j/10,min_V=min(raw),
                                      max_V=max(raw),rms_mV=raw.std()*1000,
                                      span_p01_p99_V=np.ptp(np.quantile(raw,[.01,.99])),
                                      abs_ge_9p9V_fraction=np.mean(abs(raw)>=9.9)))
                    if c==12 and rep==2:
                        ax2=axes[1,col]
                        ax2.plot(np.arange(len(raw))*100/len(raw),raw,lw=.45,color="#175873")
                        ax2.set_title(r.tag[-6:]+f"  |  window at {j/10:.1f} s",fontsize=10)
        ax.set(title=f"beta = {beta} deg",yscale="log",xlabel="Time from CH8 falling edge (s)")
        ax.axvline(0,lw=.8,color="k",ls=":")
        axes[1,col].set_xlabel("Time in raw window (ms)")
    axes[0,0].set_ylabel("CH12 broadband RMS (mV)")
    axes[1,0].set_ylabel("CH12 raw voltage (V)")
    fig.suptitle("CH12  |  all five repeats above; one actual 100 ms window per angle below")
    fig.savefig(OUT/"ch12_raw_check.png",dpi=170)
    plt.close(fig)
    pd.DataFrame(audit).to_csv(OUT/"raw_window_check.csv",index=False,encoding="utf-8-sig")


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    df,ff=extract()
    df.to_csv(OUT/"per_channel.csv",index=False,encoding="utf-8-sig")
    ff.to_csv(OUT/"per_record.csv",index=False,encoding="utf-8-sig")
    near=df[(df.distance==1.6)&~df.blank]
    draw(near)
    verify_raw(ff)
    for chs in (CH[OTHER],[i for i in CH if i not in (8,11)]):
        for col in ("gain_db","pre_mV"):
            pattern_check(near,col,chs)
    print(ff.groupby(["distance","beta","blank"])[["median_gain_db","envelope_rho","ch8_drop_mV","span_db"]].agg(["min","median","max"]).round(2).to_string())
    print(near.groupby(["beta","ch"]).gain_db.median().unstack().round(2))
