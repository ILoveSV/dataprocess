"""Visual report for pump and electrochemical narrowband transfer tests."""
import json
from html import escape

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

from narrowband_transfer_extract import OUT
from narrowband_transfer_electro import load
from narrowband_transfer_drift import follow_ridge

COLORS={"STOP":"#777777","RUN30":"#1d8580","RUN50":"#c17632"}


def save(fig,name):
    fig.savefig(OUT/name,dpi=145)
    plt.close(fig)


def pump_plots():
    dest=OUT/"pump"
    records=json.loads((dest/"records.json").read_text("utf-8"))
    predictions=pd.read_csv(dest/"model_timeline.csv")
    candidates=pd.read_csv(dest/"candidates_training_only.csv")
    first=candidates.iloc[0]
    fig,axes=plt.subplots(2,3,figsize=(15,8),layout="constrained",sharex="col")
    for col,case in enumerate(("2m1","3m1","4m1")):
        key=f"20261112_{case}"
        rec=next(r for r in records if r["key"]==key)
        with np.load(dest/"cache"/f"{key}.npz") as z:
            p=z["power"];start=z["starts"]
        k=int(first["index"])
        rms=np.sqrt(p[:,7,k])*1e6
        ref=np.sqrt(np.median(p[(start>=5)&(start<15),7,k]))*1e6
        axes[0,col].plot(start+2.5,rms,"o-",ms=3,color="#176b90",lw=1)
        axes[0,col].axhline(ref*10**(first.threshold_db/20),color="#80684f",ls="--",lw=1)
        axes[0,col].set(title=case+"｜CH8 约 4 kHz",ylabel="窄带 RMS (µV)")
        for model,color,name in [("CH8_diagnostic","#176b90","CH8 特征"),("ordinary","#ad5c44","普通通道特征")]:
            d=predictions[(predictions.key==key)&(predictions.model==model)]
            axes[1,col].plot(d.end_s,d.score,color=color,label=name,lw=1.2)
        axes[1,col].axhline(.5,color=".4",ls="--",lw=.7)
        axes[1,col].set(ylabel="运行得分",xlabel="文件内时间 (s)",ylim=(-.04,1.04))
        for ax in axes[:,col]:
            ax.axvspan(0,15,color="#555555",alpha=.13)
            for a,b,state in rec["intervals"]:
                ax.axvspan(a,b,color=COLORS[state],alpha=.09)
            ax.grid(alpha=.2)
    axes[1,0].legend(fontsize=8)
    axes[0,0].legend(handles=[Patch(facecolor=COLORS[s],alpha=.3,label=n) for s,n in
                             [("STOP","停机"),("RUN30","30 Hz"),("RUN50","50 Hz")]],
                     fontsize=8,loc="upper right")
    fig.suptitle("水泵跨日检验｜仅用 11.11 选频和训练；11.12 原样测试｜前 15 s 校准，不计准确率")
    save(fig,"01_pump_heldout_timeline.png")
    df=pd.read_csv(dest/"model_state_results.csv")
    scored=df[(df.date==20261112)&(df["mask"]=="guard0")].copy()
    scored["binary"]=np.where(scored.state=="STOP","STOP","RUN")
    counts=scored.groupby(["model","binary"])[["windows","correct"]].sum().reset_index()
    counts["recall"]=counts.correct/counts.windows
    counts.to_csv(dest/"heldout_counts.csv",index=False,encoding="utf-8-sig")
    fig,ax=plt.subplots(figsize=(10,5),layout="constrained")
    names=[("CH8_diagnostic","CH8 单独诊断"),("all","全部候选组合"),("ordinary","仅普通通道")]
    for i,(model,name) in enumerate(names):
        for offset,state,color in [(-.17,"RUN","#176b90"),(.17,"STOP","#888888")]:
            r=counts[(counts.model==model)&(counts.binary==state)].iloc[0]
            ax.bar(i+offset,r.recall,width=.3,color=color,label=state if i==0 else None)
            ax.text(i+offset,r.recall+.025,f"{int(r.correct)}/{int(r.windows)}",ha="center",fontsize=11)
    ax.set(xticks=range(3),xticklabels=[n for _,n in names],ylim=(0,1.16),ylabel="各状态识别率")
    ax.legend();ax.grid(axis="y",alpha=.2)
    fig.suptitle("11.12 全部稳定窗口｜28 个运行窗、77 个停机窗；CH8 的结果不能代表普通通道能力")
    save(fig,"02_pump_heldout_counts.png")


def legacy_plots():
    df=pd.read_csv(OUT/"legacy"/"fixed_line_contrasts.csv")
    fig,axes=plt.subplots(2,1,figsize=(15,8),layout="constrained",sharex=True)
    sub=df[(df.detector=="TC2")&(df.frequency_hz==4000)&(df.condition!="background")]
    keys=list(sub.key.unique())
    for ch,ax in [(8,axes[0]),(6,axes[1])]:
        x=sub[sub.ch==ch].set_index("key").loc[keys]
        colors=["#777777" if k.startswith("20260512") else "#176b90" if "duo" in k or "20260731" in k else "#bb6c31" for k in keys]
        ax.bar(np.arange(len(x)),x.delta_db,color=colors)
        ax.axhline(0,color=".2",lw=.8);ax.grid(axis="y",alpha=.2)
        ax.set(ylabel="相对同组 STOP (dB)",title=f"TC2 CH{ch}｜4 kHz 附近固定带功率")
    axes[1].set(xticks=range(len(keys)),xticklabels=[k.replace("2026","").replace("_tc2","") for k in keys])
    axes[1].tick_params(axis="x",rotation=70,labelsize=8)
    fig.suptitle("历史记录复核｜同频响应不是所有日期、所有通道都存在；不跨设备共用背景")
    save(fig,"03_legacy_fixed_line.png")


def electro_drift_plots():
    examples=[("3v5ma2min",1,128150),("35ma",2,143600)]
    fig,axes=plt.subplots(3,2,figsize=(14,11),layout="constrained",sharex="col")
    candidates=pd.read_csv(OUT/"electro"/"unknown_time_candidates.csv")
    audits=pd.read_csv(OUT/"electro"/"drift_audit.csv")
    for col,(case,ch,frequency) in enumerate(examples):
        t,p,meta=load(case)
        f=np.arange(p.shape[-1])*10
        show=(f>frequency-450)&(f<frequency+450)
        db=10*np.log10(np.maximum(p[:,ch-1,show],1e-30))
        im=axes[0,col].pcolormesh(t,f[show]/1000,db.T,shading="auto",cmap="viridis")
        fig.colorbar(im,ax=axes[0,col],label="PSD (dB re V²/Hz)")
        axes[0,col].axhspan((frequency-30)/1000,(frequency+30)/1000,color="#ee6666",alpha=.2)
        axes[0,col].set(title=f"{case} CH{ch}｜谱峰经过固定频带",ylabel="频率 (kHz)")
        with np.load(OUT/"electro"/f"{case}_search.npz") as z:
            fixed=np.sqrt(z["power"][:,ch-1,round(frequency/10)])*1e6
        with np.load(OUT/"electro"/f"{case}_drift.npz") as z:
            ridge=z[f"ch{ch:02d}_{frequency}_ridge_rms"]
            rf=z[f"ch{ch:02d}_{frequency}_ridge_f"]
        axes[0,col].plot(t,rf/1000,color="#f9f9f9",lw=.8)
        axes[1,col].plot(t,fixed,color="#bb6c31",label="固定频带 RMS")
        axes[1,col].plot(t,ridge,color="#176b90",label="跟踪谱峰 RMS")
        axes[1,col].set(ylabel="RMS (µV)");axes[1,col].legend(fontsize=8)
        axes[2,col].plot(t,20*np.log10(ridge/np.median(ridge)),color="#176b90")
        axes[2,col].set(ylabel="跟踪幅值相对全段中位 (dB)",xlabel="文件内时间 (s)")
        c=candidates[(candidates.case==case)&(candidates.ch==ch)&(candidates.center_hz==frequency)].iloc[0]
        for ax in axes[:,col]:
            ax.axvline(c.inferred_start_s,color="#bb6c31",ls=":",lw=1)
            ax.axvline(c.inferred_end_s,color="#bb6c31",ls=":",lw=1)
            ax.grid(alpha=.15)
    fig.suptitle("电化学中的窄带假象核对｜橙色竖线是扫描拟合时刻，不是已知操作时刻")
    save(fig,"04_electro_drift_false_positive.png")
    fig,axes=plt.subplots(2,2,figsize=(14,8),layout="constrained")
    for col,case in enumerate(("3v5ma2min","35ma")):
        with np.load(OUT/"electro"/f"{case}_drift.npz") as z:
            t=z["t"];f=z["fundamental_hz"]
        for ch in range(11):
            axes[0,col].plot(t,f[:,ch]-f[0,ch],lw=.9,label=f"CH{ch+1}")
        axes[0,col].set(title=f"{case}：自身主基频的偏移",ylabel="相对首窗频率 (Hz)",xlabel="时间 (s)")
        with np.load(OUT/"electro"/"cache"/case/"spectra.npz") as z:
            n=len(z["mean"])//10
            m=z["mean"][:n*10].reshape(n,10,12)
            rms=np.sqrt(z["variance"][:n*10].reshape(n,10,12).mean(1)+m.var(1))
        for ch in range(11):
            axes[1,col].plot(np.arange(n)+.5,20*np.log10(rms[:,ch]/np.median(rms[:,ch])),lw=.9)
        axes[1,col].set(title="原始 1 s 窗内 RMS，未减背景",ylabel="相对全段中位 (dB)",xlabel="时间 (s)")
        for ax in axes[:,col]:ax.grid(alpha=.2)
    axes[0,0].legend(ncol=4,fontsize=7)
    fig.suptitle("11.10 TC1 通道整体行为｜CH12 整体幅值异常单列；没有把 CH8 当作通断参考")
    save(fig,"05_electro_native_drift.png")


def common_ridge_plot():
    fig,axes=plt.subplots(2,3,figsize=(15,7),layout="constrained",sharex="col")
    rows=[]
    for col,case in enumerate(("back-to3v5ma","3v5ma2min","35ma")):
        t,p,meta=load(case)
        power=p[:,5]
        # Use the visible shared ridge around 190 kHz; broad location fixed for all three records.
        k=power[:,19000:19090].argmax(1)+19000
        from battery_comb_tracking import interpolate
        f=interpolate(power,k)*10
        ix=k[:,None]+np.arange(-3,4)
        rms=np.sqrt(power[np.arange(len(t))[:,None],ix].sum(1)*10)*1e6
        axes[0,col].plot(t,f/1000,color="#176b90")
        axes[1,col].plot(t,rms,color="#176b90")
        axes[0,col].set(title=case,ylabel="共享谱线位置 (kHz)")
        axes[0,col].ticklabel_format(axis="y",style="plain",useOffset=False)
        axes[1,col].set(xlabel="时间 (s)",ylabel="跟踪谱线 RMS (µV)")
        for ax in axes[:,col]:ax.grid(alpha=.2)
        rows.extend(dict(case=case,time_s=tt,frequency_hz=ff,rms_uv=rr) for tt,ff,rr in zip(t,f,rms))
    fig.suptitle("仍待核对的共同频漂｜5 mA 有回转，但背景本身也漂移；缺少独立开关时刻，不能赋为目标响应")
    save(fig,"06_electro_common_ridge.png")
    pd.DataFrame(rows).to_csv(OUT/"electro"/"common_190k_ridge.csv",index=False,encoding="utf-8-sig")


def main():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":9})
    pump_plots();legacy_plots();electro_drift_plots();common_ridge_plot()
    html='<html lang="zh"><meta charset="utf-8"><title>水泵与电化学窄带方法复核</title><style>body{font-family:Microsoft YaHei,sans-serif;max-width:1450px;margin:30px auto}img{max-width:100%}section{margin:40px 0}</style><h1>水泵与电化学窄带方法复核</h1><p><a href="README.md">结论与完整方法说明</a></p>'
    for p in sorted(OUT.glob("*.png")):
        html+=f'<section><h2>{escape(p.name)}</h2><a href="{p.name}"><img src="{p.name}"></a></section>'
    (OUT/"index.html").write_text(html+'</html>',encoding="utf-8")
    print(OUT/"index.html",flush=True)


if __name__=="__main__":
    main()
