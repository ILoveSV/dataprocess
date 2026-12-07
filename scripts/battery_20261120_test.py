"""Blind-phase period-amplitude test on equal-duration battery and control sections."""
import itertools
import json
import numpy as np
import pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from battery_20261120_extract import OUT,BANDS


def features(z):
    g=z["good"]
    m=len(z["dc"])
    ms=z["ms_dc"][:m*100].reshape(m*10,10,12).mean(1)
    # Local differences between consecutive 10 ms means; keep short edges in each 0.1 s block.
    edge=np.abs(np.diff(ms,axis=0,prepend=ms[:1])).reshape(m,10,12).max(1)*1e6
    d={"dc_uv":z["dc"][:,g]*1e6, "rms_db":20*np.log10(z["rms"][:,g]),
       "slow_db":20*np.log10(z["slow"][:,g]), "derivative_peak":z["excitation"][:,g]/z["q99"][g],
       "edge_uv":edge[:,g], "pulse3":z["pulse"][:m*100].reshape(m,100).max(axis=1)[:,None]}
    for i,(l,h) in enumerate(BANDS):
        d[f"bp_{l}_{h}"]=10*np.log10(np.maximum(z["bp"][:,g,i],1e-30))
    return d


def sections(group,duration):
    if group.startswith("50s"):
        return [("bg",2,48),("active",52,duration-1)]
    if group.startswith("侧面40s"):
        return [("active",2,38),("bg",42,duration-1)]
    return [("bg" if "背景" in group else "active",2,duration-1)]


def fit(x,t,f):
    ph=2*np.pi*t*f
    X=np.column_stack((np.ones(len(t)),t-t.mean(),np.cos(ph),np.sin(ph)))
    c=np.linalg.lstsq(X,x-x.mean(axis=0),rcond=None)[0]
    return c[2]+1j*c[3]


def main():
    rows=json.loads((OUT/"inventory.json").read_text(encoding="utf-8"))
    amps=[]; quality=[]; levels=[]; checks=[]; plotdata=[]
    for r in rows:
        tag=r["tag"]
        with np.load(OUT/"cache"/(tag+".npz")) as z:
            d=features(z)
            pulse=z["pulse"];g=z["good"];dc8=z["dc"][:,7]*1e6
            quality.append(dict(tag=tag,group=r["group"],channels=r["good"],max3=r["max_pulse"],
                                peaks_ge5=int((pulse[1000:]>=5).sum()),ch8_bias=z["bias"][7],ch11_rms_mv=z["r0"][10]*1000))
        t=(np.arange(len(dc8))+.5)/10
        for state,a,b in sections(r["group"],r["duration_s"]):
            sel=(t>=a)&(t<b)
            for key,v in d.items():
                levels.append(dict(tag=tag,state=state,feature=key,level=np.median(np.median(v[sel],axis=0))))
            for mode,b_ in [("full",b),("equal30",a+30)]:
                if b_>b:continue
                k=(t>=a)&(t<b_)
                for key,v in {**d,"diag_ch8_dc_uv":dc8[:,None]}.items():
                    for freq in (.1,.2):
                        amp=abs(fit(v[k],t[k],freq))
                        for agg,val in [("median",np.median(amp)),("q90",np.quantile(amp,.9))]:
                            amps.append(dict(tag=tag,group=r["group"],state=state,mode=mode,seconds=k.sum()/10,
                                            freq=freq,feature=key,agg=agg,amp=val))
            k=sel
            if b-a>30:
                mid=a+np.floor((b-a)/20)*10
                for key in ["dc_uv","rms_db","edge_uv"]:
                    v=d[key]
                    c1=fit(v[k&(t<mid)],t[k&(t<mid)],.1)
                    c2=fit(v[k&(t>=mid)],t[k&(t>=mid)],.1)
                    checks.append(dict(tag=tag,state=state,feature=key,
                        phase_agreement=np.median(np.real(c2*c1.conj())/np.maximum(abs(c2*c1),1e-24)),
                        projected_amp=np.median(np.real(c2*c1.conj())/np.maximum(abs(c1),1e-24))))
            if b-a>=30:
                v=d["dc_uv"][sel]
                time=t[sel]
                T=np.column_stack([np.ones(len(v)),time-time.mean()])
                res=v-T@np.linalg.lstsq(T,v,rcond=None)[0]
                med=np.median(res,axis=1)
                phase=np.floor(((time-a)%10)*5).astype(int)
                plotdata.append((tag,state,np.array([med[phase==i].mean() for i in range(50)])))
    df=pd.DataFrame(amps)
    df.to_csv(OUT/"amplitudes.csv",index=False)
    pd.DataFrame(quality).to_csv(OUT/"quality.csv",index=False)
    pd.DataFrame(levels).to_csv(OUT/"levels.csv",index=False)
    pd.DataFrame(checks).to_csv(OUT/"phase_repeat.csv",index=False)
    df=df[df["mode"].eq("equal30")&~df.feature.str.startswith("diag")]
    tab=df.pivot(index=["tag","state"],columns=["feature","freq","agg"],values="amp")
    ids=np.array(tab.index.get_level_values("tag"))
    lab=(tab.index.get_level_values("state")=="active")
    mixed=[np.where(ids==j)[0] for j in np.unique(ids) if (ids==j).sum()==2]
    singles=np.array([i for i,j in enumerate(ids) if (ids==j).sum()==1])
    null=[]
    for ones in itertools.combinations(singles,lab[singles].sum()):
        for flips in itertools.product([0,1],repeat=len(mixed)):
            l=np.zeros(len(ids),dtype=bool);l[list(ones)]=True
            for pair,flip in zip(mixed,flips):l[pair[flip]]=True
            null.append(l)
    ranks=stats.rankdata(tab.values,axis=0)
    scores=np.array([ranks[l].mean(0) for l in null])
    obs=ranks[lab].mean(0)
    nr=lab.sum();nb=(~lab).sum()
    result=pd.DataFrame(index=tab.columns)
    result["active_median"]=np.median(tab.values[lab],axis=0)
    result["bg_median"]=np.median(tab.values[~lab],axis=0)
    result["bg_max"]=tab.values[~lab].max(0)
    result["auc"]=(obs-(nr+1)/2)/nb
    result["p"]=(scores>=obs-1e-10).mean(0)
    result["family_p"]=(scores.max(1)[:,None]>=obs-1e-10).mean(0)
    result.sort_values("p").to_csv(OUT/"equal30_test.csv")
    fig,ax=plt.subplots(1,2,figsize=(11,4),sharey=True)
    for tag,state,line in plotdata:
        ax[int(state=="active")].plot(np.arange(50)/5+.1,line,label=tag)
    for a,name in zip(ax,["Background","Battery cycling"]):
        a.set(xlabel="Phase from segment start (s)",title=name);a.legend(fontsize=7,ncol=2)
    ax[0].set_ylabel("Detrended array median (microvolt)")
    fig.tight_layout();fig.savefig(OUT/"folded_dc.png",dpi=150);plt.close(fig)
    print("Equal-duration sections / permutations",len(tab),len(null))


if __name__=="__main__":
    main()
