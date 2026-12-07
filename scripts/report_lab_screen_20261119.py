"""Diagnostics and control comparisons from the two laboratory feature tables."""
import numpy as np
import pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from screen_lab_tank_20261119 import OUT, BASE
from analyze_20261112_pump import CASES


def tank():
    files=pd.read_csv(OUT/"tank_files.csv")
    sec=pd.read_csv(OUT/"tank_seconds.csv")
    bg=files.condition.isin(["blank","empty"])
    summaries=[]
    for (tc,cond),g in files.groupby(["detector","condition"]):
        summaries.append(dict(detector=tc,condition=cond,files=len(g),hits=(g.clusters>0).sum(),
                              baseline_mv=g.baseline_mv.median(),min_score=g.diff3.min(),max_score=g.diff3.max(),
                              duration_postcal_min=(g.seconds-1).sum()/60,
                              end_rms95_abs_db=g.end_rms_db.abs().quantile(.95),
                              end_dc95_abs_uv=g.end_dc_uv.abs().quantile(.95)))
    pd.DataFrame(summaries).to_csv(OUT/"tank_summary.csv",index=False)
    f=sec[sec.second.between(1,10)].groupby("file")
    assert f.size().eq(10).all() and len(f)==len(files)
    fixed=f[["dc_uv","abs_channel_dc_uv","rms_db"]].median().join(
        f[["diff3","haar1_3","haar10_3","haar50_3","peak_mv"]].max())
    fixed=fixed.join(files.set_index("file")[["detector","condition","date"]])
    fixed.to_csv(OUT/"tank_fixed10s.csv")
    rows=[]
    for target,negative,positive in [("weak_vs_controls",["blank","empty"],["fresh","salt_low"]),
                                      ("empty_vs_blank",["blank"],["empty"])]:
        sub=fixed[fixed.condition.isin(negative+positive)]
        for family,cols in [("slow",["dc_uv","abs_channel_dc_uv","rms_db"]),
                            ("transient",["diff3","haar1_3","haar10_3","haar50_3"]),
                            ("all_relative",["dc_uv","abs_channel_dc_uv","rms_db","diff3","haar1_3","haar10_3","haar50_3"])]:
            for tc in ("TC1","TC2"):
                train=sub[sub.detector!=tc]
                test=sub[sub.detector==tc]
                model=make_pipeline(StandardScaler(),LogisticRegression(C=.1,class_weight="balanced"))
                model.fit(train[cols],train.condition.isin(positive))
                guess=model.predict(test[cols])
                for c,g in test.assign(predicted_positive=guess).groupby("condition"):
                    rows.append(dict(target=target,family=family,test_detector=tc,condition=c,
                                     true_positive_class=c in positive,files=len(g),positive_flags=g.predicted_positive.sum()))
    pd.DataFrame(rows).to_csv(OUT/"tank_cross_detector.csv",index=False)
    fig,axes=plt.subplots(1,2,figsize=(11,4.5),sharey=False)
    for ax,tc in zip(axes,["TC1","TC2"]):
        sub=files[files.detector==tc]
        for i,c in enumerate(["blank","empty","fresh","salt_low","salt_high"]):
            v=sub[sub.condition==c].diff3
            ax.scatter(i+np.linspace(-.14,.14,len(v)),v,s=20,alpha=.7)
        ax.axhline(5,color="black",ls="--",lw=1)
        ax.set_xticks(range(5),["Blank","Empty","Fresh","Salt low","Salt high"])
        ax.set_yscale("log"); ax.set_ylim(.8,600); ax.set_title(tc)
        ax.set_ylabel("Third-channel transient score (max / baseline)")
    fig.tight_layout();fig.savefig(OUT/"tank_event_screen.png",dpi=155);plt.close(fig)
    assert len(files)==151 and bg.sum()==90 and not files.loc[bg,"clusters"].any()


def pump():
    d=pd.read_csv(OUT/"pump_windows.csv")
    controls=d[d.control & d.usable & (d.start_s>=15)]
    rows=[]
    for case,g in controls.groupby("case"):
        for col in ["dc_uv","rms","b80_200k","coh_80000_199900"]:
            x=g[col]
            rows.append(dict(case=case,feature=col,n=len(x),lag1=x.autocorr(1),
                             start_median=x.iloc[:3].median(),end_median=x.iloc[-3:].median(),
                             delta=x.iloc[-3:].median()-x.iloc[:3].median(),
                             spearman_time=stats.spearmanr(g.start_s,x).statistic))
    pd.DataFrame(rows).to_csv(OUT/"pump_background_drift.csv",index=False)
    contrasts=pd.read_csv(OUT/"pump_file_contrasts.csv")
    ranks=[]
    for feature,g in contrasts.groupby("feature"):
        paired=g[g.kind.str.startswith("RUN")].dropna(subset=["delta"])
        a=paired[paired.date==1111].delta
        b=paired[paired.date==1112].delta
        drift=g[g.kind.str.startswith("STOP")].delta.abs()
        nonzero=a[a!=0]
        pv=stats.binomtest((nonzero>0).sum(),len(nonzero)).pvalue if len(nonzero) else 1
        ranks.append(dict(feature=feature,old_files=len(a),old_positive=(a>0).sum(),old_median=a.median(),
                          old_sign_p=pv,new_paired_files=len(b),new_positive=(b>0).sum(),new_median=b.median(),
                          control_abs_drift_median=drift.median(),control_abs_drift_max=drift.max()))
    ranks=pd.DataFrame(ranks)
    ranks["old_sign_q_bh"]=stats.false_discovery_control(ranks.old_sign_p)
    ranks.to_csv(OUT/"pump_feature_evidence.csv",index=False)
    g=controls[controls.case=="back2"]
    x=g.b80_200k.to_numpy()
    fig,axs=plt.subplots(2,2,figsize=(8.8,6.1))
    axs[0,0].plot(g.start_s+5,x,".-")
    axs[0,0].set(xlabel="Window end (s)",ylabel="Band power vs baseline (dB)",title="Run sequence")
    axs[0,1].scatter(x[:-1],x[1:],s=18)
    axs[0,1].set(xlabel="Previous 5 s (dB)",ylabel="Next 5 s (dB)",title="Lag 1")
    axs[1,0].hist(x,bins=7,color="#27746a")
    axs[1,0].set(xlabel="Band power vs baseline (dB)",ylabel="Windows",title="Histogram")
    stats.probplot(x,plot=axs[1,1]);axs[1,1].set(ylabel="Observed (dB)",title="Normal Q-Q")
    fig.suptitle("TC2 / back2 / powered STOP / 80-199.9 kHz")
    fig.tight_layout();fig.savefig(OUT/"pump_stop_4plot.png",dpi=150);plt.close(fig)
    scores=pd.read_csv(OUT/"pump_scores.csv")
    z=scores[(scores.split=="1112_replay")&(scores.task=="run")&(scores.guard==0)&(scores.subset=="all")]
    a=z.pivot(index="family",columns="true",values="sum").div(z.pivot(index="family",columns="true",values="count"))
    a=a.sort_values("STOP")
    fig,ax=plt.subplots(figsize=(8.8,5.2));a.plot.barh(ax=ax,color=["#237568","#be653a"])
    ax.set(xlabel="Fraction correctly labeled",ylabel="",xlim=(0,1.02),title="TC2 / Nov 11 training, Nov 12 replay (28 RUN, 77 STOP windows)")
    fig.tight_layout();fig.savefig(OUT/"pump_feature_replay.png",dpi=150);plt.close(fig)
    assert d.filename.nunique()==13 and controls.groupby("case").size().sum()==72
    # Historical QC uses another FFT/coherence estimator; keep its effect sizes separate.
    older=pd.read_csv(BASE/"analysis/coherence_precision_audit_20260908/features.csv")
    cfg=[k for k in older.config.unique() if "64" in k and "common" in k and "strict" not in k]
    if len(cfg)==1:
        older[older.config.eq(cfg[0])].to_csv(OUT/"historical_pump_coherence.csv",index=False)


def switches():
    pred=pd.read_csv(OUT/"pump_predictions.csv")
    z=pred[(pred.split=="1112_replay") & pred.label0.isin(["RUN30","RUN50","STOP"])].pivot(
        index=["case","start_s","family","label0"],columns="task",values="pred").reset_index()
    z["decision"]=z.speed.where(z.run.eq("RUN"),"STOP")
    z.groupby(["family","label0","decision"]).size().to_csv(OUT/"pump_three_state_counts.csv",header=["windows"])
    pred=pred[(pred.split=="1112_replay")&(pred.task=="run")]
    records=[]
    for (case,family),g in pred.groupby(["case","family"]):
        g=g.sort_values("start_s")
        assert (g.start_s.diff().dropna()==5).all()
        horizon=int(g.start_s.iloc[-1]+5)
        state="STOP"; pending=0; flags=[]
        for t,v in zip(g.start_s+5,g.pred):
            pending=0 if v==state else pending+1
            if pending==2:
                state=v;flags.append((t,v));pending=0
        state="STOP";commands=[]
        for t,v in CASES.get(case,(None,[]))[1]:
            v="STOP" if v=="STOP" else "RUN"
            if v!=state:
                commands.append((t,v))
                state=v
        used=set()
        for i,(t,v) in enumerate(commands):
            deadline=min(t+20,horizon,commands[i+1][0] if i+1<len(commands) else np.inf)
            candidates=[(j,at) for j,(at,s) in enumerate(flags) if s==v and t<at<=deadline and j not in used]
            found=None
            if candidates:
                j,found=candidates[0];used.add(j)
            records.append(dict(case=case,family=family,kind="command",target=v,command_s=t,
                                response_end_s=found,available_s=deadline-t,matched=found is not None))
        for j,(t,v) in enumerate(flags):
            if j not in used:
                records.append(dict(case=case,family=family,kind="unmatched_flag",target=v,
                                    command_s=None,response_end_s=t,available_s=None,matched=False))
    pd.DataFrame(records).to_csv(OUT/"pump_switch_replay.csv",index=False)


if __name__=="__main__":
    tank()
    pump()
    switches()
