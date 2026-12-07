"""Sensitivity checks and focused plots; no raw source writes."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from smu_feature_study import OUT, correlation, time_bins
from smu_local_projection import project_windows
from shape_plots import plt


def local_widths(inv):
    rows=[]
    for rec in inv.to_dict("records"):
        with np.load(OUT/"traces"/(rec["tag"]+".npz")) as z:
            t,x,v=z["t"],z["current_na"],z["voltage_v"]
        end=5. if rec["condition"]=="注水+信号源" else 10.
        if t[-1]<end: continue
        reference=t<1; post=(t>=1)&(t<end)
        for width in (.1,.2,.5,1.):
            bt,loc,amp,noise,n=project_windows(t,x,width)
            ok=(bt>=1)&(bt<end)&np.isfinite(loc)
            raw=time_bins(t,x,width)[1]
            value=-float(np.min(loc[ok]-np.nanmedian(loc[bt<1])))
            row=dict(tag=rec["tag"],group=rec["group"],end_s=end,width_s=width,
                     negative_offset_na=value,raw_bin_negative_na=-float(np.nanmin(raw[ok]-np.median(x[reference]))))
            rows.append(row)
        if np.isfinite(v).all() and np.std(v[reference])>1e-8:
            hv=np.column_stack([np.ones(reference.sum()),v[reference]-np.mean(v[reference])])
            beta=np.linalg.lstsq(hv,x[reference],rcond=None)[0]
            resid=x-(beta[0]+beta[1]*(v-np.mean(v[reference])))
            rec["voltage_regressed_negative_na"]=-float(np.min(resid[post]))
            rec["voltage_regressed_positive_na"]=float(np.max(resid[post]))
            rec["base_IV_corr"]=correlation(x[reference],v[reference])
        else:
            rec["voltage_regressed_negative_na"]=np.nan
            rec["voltage_regressed_positive_na"]=np.nan
            rec["base_IV_corr"]=np.nan
        rec["end_s"]=end
        yield rec,rows[-4:]


def dose_checks():
    d=pd.read_csv(OUT/"local_projection_features.csv")
    d=d[d.distance_m.isin([.85,1.7])&d.end_s.eq(10)].copy()
    d["normalised_peak"]=d.local_offset_negative_na/d.local_50amp_baseline_na
    rows=[]
    for train,test in ((.85,1.7),(1.7,.85)):
        a=d[d.distance_m.eq(train)]; b=d[d.distance_m.eq(test)]
        model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=2000))
        model.fit(a[["normalised_peak"]],a.excitation_v)
        yp=model.predict(b[["normalised_peak"]])
        rows.append(dict(train_m=train,test_m=test,n=len(b),correct=int(np.sum(yp==b.excitation_v)),
            confusion=confusion_matrix(b.excitation_v,yp,labels=[5000,10000,15000]).tolist()))
    (OUT/"local_voltage_transfer.json").write_text(json.dumps(rows,indent=2),encoding="utf-8")
    summary=[]
    rng=np.random.default_rng(241124)
    for group,g in d.groupby("group"):
        values=g.local_offset_negative_na.to_numpy()
        med=np.median(values)
        boot=np.median(rng.choice(values,(4000,len(values)),replace=True),axis=1)
        lo,hi=np.quantile(boot,[.025,.975])
        summary.append(dict(group=group,n=len(g),median_na=med,q25_na=np.quantile(values,.25),
            q75_na=np.quantile(values,.75),min_na=values.min(),max_na=values.max(),
            bootstrap_low_na=lo,bootstrap_high_na=hi))
    pd.DataFrame(summary).to_csv(OUT/"dose_summary.csv",index=False,encoding="utf-8-sig")


def focused_figures(inv):
    long=inv[inv.cohort.eq("battery")&inv.duration_s.gt(30)]
    timing={r["tag"]:r for r in json.loads((OUT/"battery_pulse_holdout.json").read_text(encoding="utf-8"))}
    fig,axes=plt.subplots(3,1,figsize=(13,8),layout="constrained")
    for ax,rec in zip(axes,long.itertuples()):
        with np.load(OUT/"local_projection"/(rec.tag+".npz")) as z:
            t,x=z["t"],z["offset_na"]
        ax.plot(t,x-np.nanmedian(x),lw=.8,color="#126f80",label="0.1 s慢电平")
        for j,t0 in enumerate(timing[rec.tag]["train_peaks"]):
            ax.axvline(t0,color="#777777",alpha=.6,ls=":",label="用于定时的前三个候选" if j==0 else None)
        for j,t0 in enumerate(timing[rec.tag]["test_predictions"]):
            ax.axvspan(t0-1,t0+1,color="#b25b39",alpha=.12,label="后段预报±1 s" if j==0 else None)
            ax.axvline(t0,color="#b25b39",alpha=.5,ls="--",lw=.7)
        ax.set(title=Path(rec.path).stem+f"：{rec.duration_s:.2f} s，预测 {timing[rec.tag]['matched']}/{timing[rec.tag]['n_test']} 命中候选脉冲",
               xlabel="文件相对时间 / s",ylabel="电流偏移 / nA")
        ax.legend(fontsize=8,loc="lower right")
    fig.suptitle("新海试：长记录约10.1 s负脉冲；前段定时，后段验证；没有外部开关时标")
    fig.savefig(OUT/"battery_long_prediction.png",dpi=155); plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(13,7),layout="constrained")
    for row,setting in zip(axes,("海试/16.3V","海试/20.1V")):
        for rec in inv[inv.group.eq(setting)].itertuples():
            with np.load(OUT/"local_projection"/(rec.tag+".npz")) as z:
                t,loc,rms=z["t"],z["offset_na"],z["residual_rms_na"]
            row[0].plot(t,loc-np.nanmedian(loc[t<1]),lw=.8,label=f"第{rec.repeat}次")
            row[1].plot(t,rms,lw=.9,label=f"第{rec.repeat}次")
        row[0].set(title=setting+"：慢电平",ylabel="偏移 / nA",xlabel="采集相对时间 / s")
        row[1].set(title=setting+"：本窗50 Hz投影后的残差RMS",ylabel="nA",xlabel="采集相对时间 / s",yscale="log")
        for ax in row: ax.legend(fontsize=8,ncol=3)
    fig.suptitle("新海试全部10条短记录：主特征是数秒持续的额外波动，不是稳定负电平")
    fig.savefig(OUT/"battery_short_mean_rms.png",dpi=150); plt.close(fig)
    f=pd.read_csv(OUT/"features.csv")
    f=f[f.horizon_s.eq(10)]
    fig,ax=plt.subplots(1,2,figsize=(12,4),layout="constrained")
    for rec in inv[inv.is_blank].groupby("group").first().itertuples():
        with np.load(OUT/"traces"/(rec.tag+".npz")) as z: t,x=z["t"],z["current_na"]
        ax[0].plot(t[t<.16],x[t<.16],".-",label=rec.Index,ms=3)
    ax[0].set(xlabel="真实采样时间 / s",ylabel="原始电流 / nA",title="四个方位历史空桶：原始片段"); ax[0].legend(fontsize=8)
    with np.load(OUT/"spectra.npz") as z:
        for rec in inv[inv.is_blank].groupby("group").first().itertuples():
            ax[1].plot(z["frequency_hz"],z[rec.tag+"_10"],label=rec.Index)
    ax[1].set(xlabel="拟合频率 / Hz",ylabel="归一化 Lomb–Scargle 分数",title="按不等间隔时间拟合，不按采样编号FFT",xlim=(0,100))
    ax[1].legend(fontsize=8)
    fig.suptitle("源表背景并非白噪声：约50 Hz分量突出；不据此确认物理来源或排除混叠")
    fig.savefig(OUT/"background_periodic_structure.png",dpi=150); plt.close(fig)


def main():
    inv=pd.read_csv(OUT/"inventory_qc.csv")
    iv,scales=[],[]
    for row,ss in local_widths(inv): iv.append(row); scales.extend(ss)
    pd.DataFrame(iv).to_csv(OUT/"voltage_readback_control.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(scales).to_csv(OUT/"window_sensitivity.csv",index=False,encoding="utf-8-sig")
    dose_checks(); focused_figures(inv)
    print("Final independent checks and figures completed")


if __name__=="__main__": main()
