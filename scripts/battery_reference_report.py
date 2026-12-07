"""Figures and descriptive evidence tables for the CH8-referenced search."""
import json
from html import escape

import numpy as np
import pandas as pd
from scipy import signal

from battery_20261120_extract import OUT
from battery_20261120_stack import plt, PRIMARY, DEST as STACK
from battery_reference_spectra import DEST, REGIONS, cross_coherence
from battery_20261120_test import sections

COLORS={"bg":"#777777","down":"#166c9b","up":"#bf6c2c"}
LABELS={"bg":"背景","down":"CH8 下跳后平台","up":"CH8 上跳后平台"}


def save(fig,name):
    fig.savefig(DEST/name,dpi=145)
    plt.close(fig)


def spectra():
    inv=json.loads((OUT/"inventory.json").read_text("utf-8"))
    rows=[]; bank={s:[] for s in ("bg","down","up")}
    for r in inv:
        with np.load(DEST/"spectral_cache"/f'{r["tag"]}.npz') as z:
            f=z["f"]
            p,c,count=z["psd"],z["csd"],z["counts"]
        ix=(f>=42200)&(f<=42260)
        for state in bank:
            k=REGIONS.index(state)
            if count[k]==0:
                continue
            coh=cross_coherence(p[k],c[k])
            bank[state].append((p[k],coh))
            for ch in range(12):
                power=p[k,ch,ix].sum()*10
                coherent=(p[k,ch,ix]*coh[ch,ix]).sum()*10
                transfer=c[k,ch,ix].sum()/max(p[k,7,ix].sum(),1e-300)
                rows.append(dict(tag=r["tag"],orientation="side" if "侧面" in r["group"] else "front",ch=ch+1,
                                 region=state,welch_segments=int(count[k]),rms_uv=np.sqrt(power)*1e6,
                                 coherent_rms_uv=np.sqrt(coherent)*1e6,weighted_coherence=coherent/power,
                                 transfer_gain_db=20*np.log10(max(abs(transfer),1e-30)),phase_deg=np.angle(transfer,deg=True)))
    df=pd.DataFrame(rows)
    df.to_csv(DEST/"42k_physical_by_file.csv",index=False,encoding="utf-8-sig")
    summary=df.groupby(["ch","region"]).agg(files=("tag","size"),rms_median_uv=("rms_uv","median"),
                                             rms_min_uv=("rms_uv","min"),rms_max_uv=("rms_uv","max"),
                                             coherence_median=("weighted_coherence","median"),
                                             coherence_min=("weighted_coherence","min"),coherence_max=("weighted_coherence","max"),
                                             gain_median_db=("transfer_gain_db","median")).reset_index()
    summary.to_csv(DEST/"42k_physical_summary.csv",index=False,encoding="utf-8-sig")
    fig,axes=plt.subplots(4,3,figsize=(15,11),layout="constrained")
    for i,ax in enumerate(axes.flat):
        for state in bank:
            pp=np.median([p[i] for p,_ in bank[state]],axis=0)
            use=(f>=42000)&(f<=42500)
            ax.plot(f[use]/1000,10*np.log10(pp[use]),color=COLORS[state],label=LABELS[state],lw=1.2)
        ax.axvspan(42.2,42.26,color="#d5d5d5",alpha=.3)
        ax.set(title=f"CH{i+1}"+(" · 触发参考" if i==7 else " · 单独诊断" if i==10 else ""),
               xlabel="频率 (kHz)",ylabel="PSD (dB re V²/Hz)")
        ax.grid(alpha=.2)
    axes[0,0].legend(fontsize=7)
    fig.suptitle("42.23 kHz 附近原始频谱｜各文件先分平台计算，再取文件中位；没有滤除背景")
    save(fig,"01_shared_line_psd.png")

    fig,axes=plt.subplots(4,3,figsize=(15,10),layout="constrained")
    for ch,ax in enumerate(axes.flat,1):
        sub=df[df.ch==ch]
        for j,state in enumerate(bank):
            vals=sub[sub.region==state].weighted_coherence.to_numpy()
            ax.scatter(j+np.linspace(-.13,.13,len(vals)),vals,color=COLORS[state],s=18,alpha=.8)
            ax.plot([j-.22,j+.22],[np.median(vals)]*2,color=COLORS[state],lw=2)
        ax.set(title=f"CH{ch} vs CH8"+("（自身，仅校验）" if ch==8 else ""),xticks=range(3),
               xticklabels=["背景","下跳后","上跳后"],ylim=(-.02,1.03),ylabel="带内功率加权相干度")
        ax.grid(axis="y",alpha=.2)
    fig.suptitle("相干度及跨文件重复｜每点一个文件；42.200–42.260 kHz；不等于物理独立接收证明")
    save(fig,"02_shared_line_coherence.png")

    fig,axes=plt.subplots(4,3,figsize=(15,10),layout="constrained")
    for i,ax in enumerate(axes.flat):
        for state in bank:
            coh=np.median([c[i] for _,c in bank[state]],axis=0)
            # Display envelope retains coherence maxima; analysis used every bin.
            ix=np.r_[np.arange(1,101),np.arange(100,len(f)-50,50)]
            vals=np.r_[coh[1:101], [coh[j:j+50].max() for j in np.arange(100,len(f)-50,50)]]
            ax.semilogx(f[ix],vals,color=COLORS[state],lw=.7,label=LABELS[state])
        ax.set(title=f"CH{i+1} vs CH8",xlabel="频率 (Hz)",ylabel="相干度（高频显示峰包络）",ylim=(-.02,1.03))
        ax.grid(alpha=.2)
    axes[0,0].legend(fontsize=7)
    fig.suptitle("全带相干结构概览｜0.1 s Hann / 10 Hz 网格；不把扫描最大值作为统计证据")
    save(fig,"03_full_coherence.png")
    return df,summary


def traces():
    df=pd.read_csv(DEST/"ch06_raw_predictions.csv",dtype={"tag":str})
    edges=pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    inv=json.loads((OUT/"inventory.json").read_text("utf-8"))
    fig,axes=plt.subplots(4,4,figsize=(18,10),layout="constrained")
    for ax,row in zip(axes.flat,inv):
        tag=row["tag"]
        d=df[df.tag==tag].sort_values("time_s")
        for state,color in [("bg","#777777"),("active","#176b90")]:
            z=d[d.state==state]
            ax.plot(z.time_s,z.rms_uv,color=color,lw=.85)
        ax.axhline(d.threshold_uv.iloc[0],color="#4b804e",ls="--",lw=1)
        for e in edges[edges.tag==tag].itertuples():
            ax.axvline(e.time_s,color=COLORS["down" if e.polarity<0 else "up"],alpha=.45,lw=.65)
        ax.set(title=f'{tag} · {"侧面" if "侧面" in row["group"] else "纯背景" if row["group"].startswith("403背景") else "正面"}',
               xlabel="文件内时间 (s)",ylabel="CH6 带内 RMS (µV)",ylim=(0,15))
        ax.grid(alpha=.18)
    for ax in list(axes.flat)[len(inv):]:
        ax.set_axis_off()
    fig.suptitle("CH6：不去趋势、不用 CH8 幅值输入｜每点 0.2 s 原始窄带功率；绿线由其他文件训练")
    save(fig,"04_ch06_all_files.png")
    fig,axes=plt.subplots(3,2,figsize=(14,9),layout="constrained")
    for col,tag in enumerate(("151237","154256")):
        with np.load(OUT/"ch8_rms_stack"/"moments_1ms"/f"{tag}.npz") as z:
            mean=z["mean_v"][:,7]
        n=len(mean)//100
        t=(np.arange(n)+.5)/10
        axes[0,col].plot(t,mean[:n*100].reshape(n,100).mean(1)*1000,lw=.85,color="#555555")
        axes[0,col].set(title=f"{tag}："+("先背景，后循环" if col==0 else "先循环，后背景"),ylabel="CH8 原始均值 (mV)")
        with np.load(DEST/"spectral_cache"/f"{tag}.npz") as z:
            t=z["t"]; bp=z["bandpower"][:,:,1]
        for ch in (1,2,3,4,5,6,7,9,10,12):
            axes[1,col].plot(t,np.sqrt(bp[:,ch-1])*1e6,lw=.55,alpha=.8,label=f"CH{ch}")
        axes[1,col].set(ylabel="各普通通道带内 RMS (µV)",yscale="log")
        d=df[df.tag==tag].sort_values("time_s")
        for state,color in [("bg","#777777"),("active","#176b90")]:
            subset=d[d.state==state]
            axes[2,col].plot(subset.time_s,subset.rms_uv,lw=.9,color=color,label="CH6 "+("背景" if state=="bg" else "循环"))
        axes[2,col].axhline(d.threshold_uv.iloc[0],color="#4b804e",ls="--",label="外文件阈值")
        axes[2,col].set(ylabel="CH6 带内 RMS (µV)",xlabel="文件内时间 (s)",ylim=(0,15))
        for ax in axes[:,col]:
            for e in edges[edges.tag==tag].itertuples():
                ax.axvline(e.time_s,color=COLORS["down" if e.polarity<0 else "up"],lw=.5,alpha=.4)
            ax.grid(alpha=.2)
    axes[1,0].legend(ncol=5,fontsize=7)
    axes[2,0].legend(fontsize=8)
    fig.suptitle("同一文件内的切换检验｜42.200–42.260 kHz；竖线来自 CH8，未作为 CH6 计算输入")
    save(fig,"05_mixed_record_checks.png")
    fig,axes=plt.subplots(2,2,figsize=(13,7),layout="constrained",sharex="col")
    for col,tag in enumerate(("151237","154256")):
        with np.load(OUT/"ch8_rms_stack"/"moments_1ms"/f"{tag}.npz") as z:
            mean=z["mean_v"][:,7]
        n=len(mean)//100
        axes[0,col].plot((np.arange(n)+.5)/10,mean[:n*100].reshape(n,100).mean(1)*1000,color="#555555",lw=.9)
        with np.load(DEST/"spectral_cache"/f"{tag}.npz") as z:
            n=len(z["t"])//2
            t=z["t"][:2*n].reshape(n,2).mean(1)
            rms=np.sqrt(z["bandpower"][:2*n,5,1].reshape(n,2).mean(1))*1e6
        axes[1,col].plot(t,rms,color="#176b90",lw=.9)
        threshold=df[df.tag==tag].threshold_uv.iloc[0]
        axes[1,col].axhline(threshold,color="#4b804e",ls="--",lw=1,label=f"其他文件阈值 {threshold:.2f} µV")
        axes[0,col].set(title="先背景，后循环" if col==0 else "先循环，后背景",ylabel="CH8 均值 (mV)")
        axes[1,col].set(ylabel="CH6 窄带 RMS (µV)",xlabel="文件内时间 (s)",ylim=(0,max(15,rms.max()*1.05)))
        axes[1,col].legend(fontsize=8)
        for ax in axes[:,col]:
            for e in edges[edges.tag==tag].itertuples():
                ax.axvline(e.time_s,color=COLORS["down" if e.polarity<0 else "up"],lw=.6,alpha=.4)
            ax.grid(alpha=.2)
    fig.suptitle("CH6 中可提取到与 CH8 同步的响应｜42.200–42.260 kHz；完整时间轴，无去趋势")
    save(fig,"08_ch06_reference_detail.png")


def lag_correlations():
    inv=json.loads((OUT/"inventory.json").read_text("utf-8"))
    results=[]
    fig,axes=plt.subplots(2,5,figsize=(17,7),layout="constrained")
    for r in inv:
        with np.load(DEST/"spectral_cache"/f'{r["tag"]}.npz') as z:
            n=len(z["t"])//2
            t=z["t"][:2*n].reshape(n,2).mean(1)
            db=10*np.log10(z["bandpower"][:2*n,:,1].reshape(n,2,12).mean(1))
        for state,a,b in sections(r["group"],r["duration_s"]):
            keep=(t-.1>=a)&(t+.1<=b)
            y=signal.detrend(db[keep,7])
            for ch,ax in zip(PRIMARY+1,axes.flat):
                x=signal.detrend(db[keep,ch-1])
                lag=signal.correlation_lags(len(x),len(y))*.2
                corr=signal.correlate(x,y,method="direct")/np.sqrt(np.dot(x,x)*np.dot(y,y))
                use=abs(lag)<=2
                pos=np.flatnonzero(use)[np.argmax(corr[use])]
                results.append(dict(tag=r["tag"],state=state,ch=ch,zero_lag_correlation=corr[len(x)-1],
                                    max_correlation=corr[pos],max_lag_s=lag[pos]))
                color="#777777" if state=="bg" else "#bc6c36" if "侧面" in r["group"] else "#176b90"
                ax.plot(lag[use],corr[use],color=color,alpha=.65,lw=.8)
                ax.set(title=f"CH{ch} 与 CH8",xlabel="滞后 (s)",ylabel="窄带包络相关",ylim=(-.55,1.03))
                ax.grid(alpha=.2)
    fig.suptitle("42 kHz 功率包络的滞后相关｜蓝：正面；橙：侧面；灰：背景；整段线性去趋势后比较")
    save(fig,"09_envelope_lag_correlation.png")
    pd.DataFrame(results).to_csv(DEST/"envelope_lag_correlation.csv",index=False,encoding="utf-8-sig")


def classifications():
    df=pd.read_csv(DEST/"classification_summary.csv")
    names=["dc","rms","haar","bands","comb_amp","comb_freq","comb_shape","correlation", "50Hz_only",
           "without42k","42k_only","all_regular","all_without_CH6","CH06","CH8_control"]
    labels=["电平","RMS","Haar 多尺度","宽频带功率","自身谐波幅值","自身振荡频率","自身谐波形态","通道相关",
            "仅 50 Hz 邻域","去掉 42 kHz 特征","仅 42 kHz 特征","10 通道全部","不含 CH6","CH6 全部","CH8 阳性检查"]
    fig,axes=plt.subplots(1,2,figsize=(15,9),layout="constrained")
    for ax,metric,title in zip(axes,["mean_balanced_accuracy","mean_auc"],["文件等权平衡准确率","文件等权 AUC"]):
        for offset,scheme,color,name in [(-.25,"held_file","#176b90","留一文件"),(0,"train_front","#bc6c36","正面训练→侧面"),(.25,"background_pseudo","#888888","背景伪标签")]:
            vals=[float(df[(df.model==n)&(df.scheme==scheme)][metric].iloc[0]) for n in names]
            ax.barh(np.arange(len(names))+offset,vals,height=.23,color=color,label=name)
        ax.axvline(.5,color="k",ls=":",lw=1)
        ax.set(yticks=range(len(labels)),yticklabels=labels,xlim=(0,1.03),title=title)
        ax.invert_yaxis();ax.grid(axis="x",alpha=.2)
    axes[0].legend(fontsize=8,loc="lower left")
    fig.suptitle("普通通道目标状态识别：哪些特征真正有用？｜固定正则化；整文件划分；探索性内部验证")
    save(fig,"06_method_comparison.png")
    raw=pd.read_csv(DEST/"raw_threshold_files.csv")
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout="constrained")
    channels=list(PRIMARY+1)+[8,11]
    for j,ch in enumerate(channels):
        a=raw[(raw.ch==ch)&(raw.state=="active")]
        axes[0].scatter(np.full(len(a),j),a.balanced_accuracy,s=16,color="#176b90",alpha=.7)
        axes[0].plot([j-.25,j+.25],[a.balanced_accuracy.mean()]*2,color="#142d3c",lw=2)
        b=raw[(raw.ch==ch)&(raw.state=="bg")]
        axes[1].scatter(np.full(len(b),j),b.fraction_high,s=20,color="#777777")
    for ax in axes:
        ax.set(xticks=range(len(channels)),xticklabels=[f"CH{x}" for x in channels],ylim=(-.03,1.03))
        ax.tick_params(axis="x",rotation=45);ax.grid(axis="y",alpha=.2)
    axes[0].set(title="每文件稳定平台平衡准确率",ylabel="准确率（0.5 为随机参考）")
    axes[0].axhline(.5,color="k",ls=":",lw=.8)
    axes[1].set(title="背景中被判为高幅值平台的窗口比例",ylabel="比例（不是独立事件虚警率）")
    fig.suptitle("单通道 42 kHz 幅值阈值｜不去趋势、不做测试文件归一；阈值只来自其他文件")
    save(fig,"07_raw_threshold_validation.png")


def report():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":9})
    spectra()
    traces()
    classifications()
    lag_correlations()
    files=sorted(DEST.glob("*.png"))
    html='<html lang="zh"><meta charset="utf-8"><title>CH8参考：普通通道响应调查</title><style>body{font-family:Microsoft YaHei,sans-serif;max-width:1450px;margin:32px auto}img{max-width:100%}section{margin:40px 0}a{color:#176b90}</style><h1>CH8参考：普通通道响应调查</h1><p>先看图04和05的CH6原始窄带RMS，再看01和02的谱线与相干；图06和07比较跨文件识别。</p>'
    html+='<p><a href="README.md">方法、数字与结论边界</a></p>'
    html+=''.join(f'<section><h2>{escape(p.name)}</h2><a href="{p.name}"><img src="{p.name}"></a></section>' for p in files)
    (DEST/"index.html").write_text(html+'</html>',encoding="utf-8")
    print(f"Report: {DEST/'index.html'}",flush=True)


if __name__=="__main__":
    report()
