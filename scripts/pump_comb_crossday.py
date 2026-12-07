"""Fixed-feature pump replay from the relocated E-drive TDMS files."""
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path, PureWindowsPath

import numpy as np
import pandas as pd
from scipy.signal import welch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler

from pump_comb_audit import CHANNELS, FS, ROOT, comb_clip, load_v2
from narrowband_transfer_pump import labels

OUT = ROOT / "analysis/pump_comb_crossday_20261130"
BANDS = [(1000,20000),(20000,80000),(80000,200000)]


def jobs():
    for date in ("20261111", "20261112"):
        base = ROOT/"experiments"/f"{date}_pump"
        for directory in sorted((base/"cache").iterdir()):
            case = directory.name
            if case == "back" or not directory.is_dir():
                continue
            m = json.loads((directory/"metadata.json").read_text("utf-8"))
            parts = PureWindowsPath(m["source"]).parts
            date_dir = "11."+date[-2:]
            path = Path("E:/Lab/raw")/date_dir/parts[-2]/parts[-1]
            assert path.stat().st_size == m["bytes"], path
            health = {h["channel_index"]:h for h in m["health"]}
            good = tuple(c for c in CHANNELS if not any(health[c][s] for s in ("automatic_bad","automatic_suspect")))
            yield date,case,path,m["duration_s"],good


def extract(job):
    date,case,path,dur,good=job
    starts=np.arange(0,int(dur//5)*5,5)
    states,_=labels(case,date,starts,dur,guard=0)
    v2=load_v2()
    params=v2.Params()
    rows=[]
    for start,y in zip(starts,states):
        if y=="UNKNOWN" and not 5<=start<15:
            continue
        x,r,fail,_=comb_clip(v2,"pump",path,start+1.9,1.2,good)
        for j,c in enumerate(good):
            if c in fail:
                continue
            f0,*_=v2.estimate_f0(x[j],FS,params)
            f,p=welch(np.stack((x[j],x[j]-r[j],r[j]))[:,40000:-40000],fs=FS,nperseg=40000)
            row=dict(date=date,case=case,file=path.name, start_s=start,state=y,ch=c,f0=f0)
            for k,(lo,hi) in enumerate(BANDS):
                use=(f>=lo)&((f<hi) if hi<200000 else (f<=hi))
                for name,power in zip(("raw","periodic","clean"),p[:,use].sum(axis=1)*10):
                    row[f"{name}{k}"]=10*np.log10(max(power,1e-30))
            rows.append(row)
    pd.DataFrame(rows).to_csv(OUT/f"{date}_{case}.csv",index=False)
    print(date,case,good,len(rows),flush=True)


def feature_table(jobs):
    keys=["date","case","ch"]
    d=pd.concat([pd.read_csv(OUT/f"{date}_{case}.csv",dtype={"date":str,"case":str}) for date,case,*_ in jobs])
    power=[f"{b}{k}" for b in ("raw","periodic","clean") for k in range(3)]
    ref=d[d.start_s.isin([5,10]) & d.state.eq("STOP")].groupby(keys)[power+["f0"]].agg(["median","count"])
    ok=ref.xs("count",axis=1,level=1).eq(2).all(axis=1)
    ref=ref.loc[ok].xs("median",axis=1,level=1).add_suffix("_ref")
    d=d.join(ref,on=keys).dropna(subset=["f0_ref"])
    for p in power:
        d[p+"_delta"]=d[p]-d[p+"_ref"]
    d["drift_ppm"]=1e6*(d.f0/d.f0_ref-1)
    d.to_csv(OUT/"channel_windows.csv",index=False)
    d=d[(d.start_s>=15)&d.state.ne("UNKNOWN")]
    g=d.groupby(["date","case","start_s","state"])
    delta=[p+"_delta" for p in power]
    a=g[power+delta+["drift_ppm"]].median()
    a["drift_spread"]=g.drift_ppm.quantile(.75)-g.drift_ppm.quantile(.25)
    a["n_ch"]=g.ch.nunique()
    a=a.reset_index().query("n_ch>=2").copy()
    a["run"]=a.state.str.startswith("RUN").astype(int)
    a.to_csv(OUT/"array_windows.csv",index=False)
    return a


def replay(d):
    cols=lambda b,s="": [f"{b}{i}{s}" for i in range(3)]
    raw, period, clean=(cols(x,"_delta") for x in ("raw","periodic","clean"))
    drift=["drift_ppm","drift_spread"]
    sets={"raw_abs":cols("raw"),"clean_abs":cols("clean"),"raw_relative":raw,
          "periodic_relative":period,"clean_relative":clean,"clean_plus_drift":clean+drift,
          "clean_plus_periodic":clean+period,"drift_only":drift,"elapsed_only":["start_s"]}
    preds=[]; results=[]
    for train_date,test_date in (("20261111","20261112"),("20261112","20261111")):
        train=d[d.date.eq(train_date)]
        test=d[d.date.eq(test_date)]
        for label,features in sets.items():
            model=make_pipeline(RobustScaler(), LogisticRegression(C=1.,class_weight="balanced",max_iter=500))
            model.fit(train[features],train.run)
            train_run_scores=model.predict_proba(train[train.run.eq(1)][features])[:,1]
            threshold=float(np.sort(train_run_scores)[int(.10*len(train_run_scores))])
            pred=test[["date","case","start_s","state","run"]].copy()
            pred["score"]=model.predict_proba(test[features])[:,1]
            pred["prediction"]=(pred.score>=.5).astype(int)
            pred["at_train90"]=(pred.score>=threshold).astype(int)
            pred["recipe"]=label
            pred["train_date"]=train_date
            preds.append(pred)
            run=pred[pred.run.eq(1)]; stop=pred[pred.run.eq(0)]
            full=stop[stop.case.str.startswith("back")]
            tp=int(run.prediction.sum()); tn=int((stop.prediction==0).sum())
            results.append(dict(train=train_date,test=test_date,recipe=label,
                                run_correct=tp,run_n=len(run),stop_correct=tn,stop_n=len(stop),
                                full_stop_false=int(full.prediction.sum()),full_stop_n=len(full),
                                train90_threshold=threshold,
                                train90_run_correct=int(run.at_train90.sum()),
                                train90_full_false=int(full.at_train90.sum()),
                                balanced_accuracy=(tp/len(run)+tn/len(stop))/2,
                                auc=roc_auc_score(pred.run,pred.score)))
    p=pd.concat(preds,ignore_index=True)
    p.to_csv(OUT/"predictions.csv",index=False)
    summary=pd.DataFrame(results)
    summary.to_csv(OUT/"results.csv",index=False)
    p.groupby(["train_date","recipe","date","case","run"]).agg(
        windows=("prediction","size"), voted_run=("prediction","sum"),
        voted_run_train90=("at_train90","sum"), score_median=("score","median")
    ).to_csv(OUT/"by_file.csv")
    print(summary.round(3).to_string(index=False))
    from shape_plots import plt
    fig,axes=plt.subplots(1,2,figsize=(12.4,4.6),layout="constrained",sharey=True)
    fig.suptitle("水泵启停：按日期留出，比较特征输入",fontsize=14)
    names=["原始绝对","去梳绝对","原始相对","周期模型相对","去梳相对",
           "去梳 + 漂移","去梳 + 周期","仅漂移","仅经过时间"]
    for ax,(_,g) in zip(axes,summary.groupby("test",sort=False)):
        i=np.arange(len(g))
        ax.barh(i-.15,100*g.run_correct/g.run_n,height=.28,color="#14766E",label="运行识别率")
        ax.barh(i+.15,100*g.stop_correct/g.stop_n,height=.28,color="#AF582C",label="停机识别率")
        if g.full_stop_n.iloc[0]:
            ax.scatter(100*(1-g.full_stop_false/g.full_stop_n),i+.15,s=23,color="#252A32",
                       label="全程停机识别率",zorder=3)
        ax.set(title=f"留出 {g.test.iloc[0][-4:-2]}.{g.test.iloc[0][-2:]}",xlim=(0,102),
               yticks=i,yticklabels=names,xlabel="正确识别比例 (%)")
        ax.legend(frameon=False,fontsize=8,loc="lower right")
    axes[0].invert_yaxis()
    fig.savefig(OUT/"comparison.png",dpi=155)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    work=list(jobs())
    with ProcessPoolExecutor(max_workers=4) as e:
        list(e.map(extract,[j for j in work if not (OUT/f"{j[0]}_{j[1]}.csv").is_file()]))
    replay(feature_table(work))


if __name__=="__main__":
    main()
