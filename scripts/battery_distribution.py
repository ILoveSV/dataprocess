"""Raw-sample distribution changes conditioned on CH8 timing."""
import json
from concurrent.futures import ThreadPoolExecutor
from itertools import product

import numpy as np
import pandas as pd

from battery_20261120_extract import OUT
from battery_20261120_stack import DEST as STACK, PRIMARY, plt
from tdms_preflight import scan

DEST=OUT/"distribution"
QS=np.array([.001,.01,.25,.5,.75,.99,.999])


def extract(row):
    tag=row["tag"]
    cycles=pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    edges=pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    intervals=[]
    for r in cycles[cycles.tag==tag].itertuples():
        if r.state=="bg":
            intervals.append((r.start_s,r.end_s,"background"))
        else:
            names=("down_plateau","up_plateau") if r.starting_polarity<0 else ("up_plateau","down_plateau")
            intervals.extend([(r.start_s+.7,r.mid_s-.7,names[0]),
                              (r.mid_s+.7,r.end_s-.7,names[1])])
    for r in edges[edges.tag==tag].itertuples():
        intervals.append((r.time_s-.1,r.time_s+.1,"down_edge" if r.polarity<0 else "up_edge"))
    accum={}
    records=[]

    def consume(key,x):
        if key not in accum:
            accum[key]=[np.empty(0),0,len(accum)+1]
        tail,n,ch=accum[key]
        x=np.concatenate((tail,x))
        count=len(x)//40000
        for i in range(count):
            t=(n+i*40000+20000)/400000
            labels=[name for a,b,name in intervals if a<=t<b]
            if not labels:
                continue
            v=x[i*40000:(i+1)*40000].astype(float)
            mean=v.mean()
            y=v-mean
            rms=np.sqrt(np.mean(y*y))
            q=np.quantile(y,QS)
            mad=np.median(abs(y-np.median(y)))
            metrics=dict(mean_v=mean,rms_uv=rms*1e6,mad_uv=mad*1e6,iqr_uv=(q[4]-q[2])*1e6,
                         excess_kurtosis=np.mean(y**4)/max(rms**4,1e-40)-3,
                         crest=np.max(abs(y))/max(rms,1e-20),
                         **{f"center_q{p:g}_uv":z*1e6 for p,z in zip(QS,q)},
                         **{f"raw_q{p:g}_v":z+mean for p,z in zip(QS,q)})
            for name in labels:
                records.append(dict(tag=tag,ch=ch,region=name,time_s=t,**metrics))
        accum[key]=[x[count*40000:].copy(),n+count*40000,ch]
    qc=list(scan(row["source"],on_chunk=consume))
    if not all(r["integrity_ok"] and r["time_compatible"] for r in qc):
        raise ValueError(tag)
    pd.DataFrame(records).to_csv(DEST/f"{tag}_windows.csv",index=False)
    print(f"{tag}: {len(records)} channel-windows",flush=True)
    return qc


def report():
    df=pd.concat([pd.read_csv(p,dtype={"tag":str}) for p in sorted(DEST.glob("*_windows.csv"))])
    metrics=[c for c in df if c not in ("tag","ch","region","time_s")]
    means=df.groupby(["tag","ch","region"])[metrics].mean()
    means.to_csv(DEST/"file_region_means.csv")
    contrasts=[]
    for a,b,label in [("down_plateau","up_plateau","plateau"),
                       ("down_edge","down_plateau","down_edge"),
                       ("up_edge","up_plateau","up_edge")]:
        left=means.xs(a,level="region")
        right=means.xs(b,level="region")
        diff=left-right
        for (tag,ch),r in diff.iterrows():
            for key,v in r.items():
                contrasts.append(dict(tag=tag,ch=ch,contrast=label,metric=key,difference=v))
    d=pd.DataFrame(contrasts).dropna()
    d.to_csv(DEST/"file_contrasts.csv",index=False)
    primary=d[d.ch.isin(PRIMARY+1)&~d.metric.str.startswith("raw_")&d.metric.ne("mean_v")]
    table=primary.pivot(index="tag",columns=["contrast","ch","metric"],values="difference").dropna(axis=1)
    x=table.to_numpy()
    meaningful=np.max(abs(x),axis=0)>1e-8
    table=table.loc[:,meaningful]
    x=x[:,meaningful]
    signs=np.array(list(product((-1,1),repeat=len(x))))
    null=signs@x/len(x)
    sd=np.sqrt(np.mean(null**2,axis=0)).clip(1e-20)
    maximum=np.max(abs(null/sd),axis=1)
    observed=x.mean(0)
    p=(maximum[:,None]+1e-12>=abs(observed/sd)).mean(0)
    result=pd.DataFrame(dict(contrast=table.columns.get_level_values(0),ch=table.columns.get_level_values(1),
                             metric=table.columns.get_level_values(2),mean_difference=observed,
                             positive_files=(x>0).sum(0),files=len(x),p_max=p))
    result.to_csv(DEST/"screen.csv",index=False)
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    for mode in ("center","raw"):
        fig,axes=plt.subplots(4,3,figsize=(12,10),layout="constrained")
        for ch,ax in enumerate(axes.flat,1):
            curves={}
            for region in ("background","down_plateau","up_plateau","down_edge","up_edge"):
                block=means.xs((ch,region),level=("ch","region"))
                cols=[f"{mode}_q{p:g}_"+("uv" if mode=="center" else "v") for p in QS]
                curves[region]=block[cols].mean().to_numpy()
            bg=curves["background"]
            ax.plot(bg,bg,color=".6",ls="--",lw=.7)
            for region,label in [("down_plateau","下跳后平台"),("up_plateau","上跳后平台"),
                                  ("down_edge","下跳边沿"),("up_edge","上跳边沿")]:
                ax.plot(bg,curves[region],"o-",ms=3,lw=.9,label=label)
            ax.set(title=f"CH{ch}",xlabel="背景分位数",ylabel="条件分位数")
        axes[0,0].legend(fontsize=7)
        fig.suptitle(("局部去均值 (µV)" if mode=="center" else "原始电压 (V)")+
                     "：按文件等权的分位数对照（非全部样本合并 Q–Q）")
        fig.savefig(DEST/f"quantiles_{mode}.png",dpi=140)
        plt.close(fig)
    print(result.sort_values("p_max").head(10).to_string(index=False))


def main():
    DEST.mkdir(exist_ok=True)
    rows=json.loads((OUT/"inventory.json").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        qc=list(pool.map(extract,rows))
    (DEST/"preflight.json").write_text(json.dumps(qc,ensure_ascii=False,indent=2),encoding="utf-8")
    report()


if __name__=="__main__":
    main()
