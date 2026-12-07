"""Causal replay of local residual-energy states; no ON/OFF truth claimed."""
import json

import numpy as np
import pandas as pd

from smu_feature_study import OUT
from shape_plots import plt


def replay(t,noise,threshold):
    reference=float(np.nanmedian(noise[t<1]))
    ratio=noise/max(reference,1e-12)
    active=False; consecutive=0; edges=[]; labels=np.full(len(t),np.nan)
    for j,(when,value) in enumerate(zip(t,ratio)):
        if when<1: continue
        if not np.isfinite(value): consecutive=0; continue
        criterion=value<(np.sqrt(threshold)) if active else value>threshold
        consecutive=consecutive+1 if criterion else 0
        if consecutive>=2:
            active=not active; consecutive=0
            edges.append(dict(time_s=float(when+.05),active=active))
        labels[j]=int(active)
    return reference,ratio,labels,edges


def main():
    inv=pd.read_csv(OUT/"inventory_qc.csv")
    f=pd.read_csv(OUT/"local_projection_features.csv")
    cal=f[f.is_blank & f.repeat.le(3)&f.end_s.eq(10)]
    threshold=float(cal.local_noise_max_ratio.max())
    records,events=[],[]; shows=[]
    for rec in inv[inv.is_blank|inv.cohort.eq("battery")].itertuples():
        with np.load(OUT/"local_projection"/(rec.tag+".npz")) as z:
            t,noise=z["t"],z["residual_rms_na"]
        ref,ratio,labels,edges=replay(t,noise,threshold)
        records.append(dict(tag=rec.tag,path=rec.path,group=rec.group,reference_na=ref,
                            calibration_blank=bool(rec.is_blank and rec.repeat<=3),
                            n_rises=sum(e["active"] for e in edges),n_falls=sum(not e["active"] for e in edges),
                            threshold=threshold,max_ratio=float(np.nanmax(ratio[t>=1]))))
        events.extend(dict(tag=rec.tag,path=rec.path,**e) for e in edges)
        if rec.cohort=="battery" and rec.duration_s<30: shows.append((rec,t,ratio,labels))
    pd.DataFrame(records).to_csv(OUT/"causal_replay_records.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(events).to_csv(OUT/"causal_replay_edges.csv",index=False,encoding="utf-8-sig")
    fig,axes=plt.subplots(5,2,figsize=(13,11),layout="constrained")
    for ax,(rec,t,ratio,labels) in zip(axes.T.flat,shows):
        positive=ratio[np.isfinite(ratio)&(ratio>0)]
        low,high=float(positive.min()/1.3),float(positive.max()*1.3)
        ax.plot(t+.05,ratio,color="#147e8a",lw=.85,label="残差RMS / 首秒参考")
        ax.axhline(threshold,color="#ac5f3c",lw=.7,ls="--",label="启动阈值")
        ax.fill_between(t+.05,low,high,where=labels==1,color="#b26f2c",alpha=.1,label="活动候选")
        ax.set(yscale="log",ylim=(low,high),xlabel="因果输出时刻 / s",ylabel="比值",
               title=rec.group+f" 第{rec.repeat}条")
    axes[0,0].legend(fontsize=7)
    fig.suptitle("新海试短记录：阈值仅来自12份历史空桶，两窗确认；未用5秒定时表强制切换")
    fig.savefig(OUT/"battery_causal_replay.png",dpi=145); plt.close(fig)
    (OUT/"causal_replay_config.json").write_text(json.dumps(dict(
        window_s=.1,initial_reference_s=1,threshold_on=threshold,threshold_off=np.sqrt(threshold),
        consecutive_windows=2,threshold_source="12 historical tank blanks, first 10 seconds",
        status="historical exploratory causal replay; not physical switch ground truth; not online deployment"),indent=2),encoding="utf-8")
    print(pd.DataFrame(records).groupby("group")[["n_rises","n_falls"]].agg(["count","min","max"]).to_string())


if __name__=="__main__": main()
