"""Visual comparisons for time, channel identity and nominal state changes."""

import json

import numpy as np
import pandas as pd

from audit_intrinsic_waveform_fingerprint import CACHE, DEST, INVENTORY, ORDERS, coefficients, unit
from battery_20261120_stack import DEST as STACK
from battery_comb_report import timing
from battery_comb_tracking import DEST as TRACK, OUT as BATTERY
from battery_reference_spectra import DEST as SPECTRA
from narrowband_transfer_pump import labels
from shape_plots import plt


def across_days():
    tests=pd.read_csv(DEST/"held_day_matches.csv")
    bases=pd.read_csv(INVENTORY/"per_record_fundamentals.csv")
    bases=bases[bases.verified & bases.detector.eq("TC2") & bases.ch.eq(1)]
    dates=("2026-05-12","2026-08-06","2026-11-09","2026-11-20")
    phase=np.arange(256)/256
    basis=np.exp(2j*np.pi*phase[:,None]*ORDERS)
    templates={}
    for day in dates:
        cs=[]; frequencies=[]
        for r in bases[bases.day.eq(day)].itertuples():
            with np.load(CACHE/f"{r.key}.npz") as z:
                cs.append(unit(coefficients(z["example"][:,0].astype(float),r.frequency_hz)))
            frequencies.append(r.frequency_hz)
        templates[day]=(np.mean(cs,axis=0),np.median(frequencies))
    fig,axes=plt.subplots(1,3,figsize=(15.5,4.75),layout="constrained",gridspec_kw={"width_ratios":[1.1,1,1]})
    for day,c in zip(dates,("#7c7b77","#a45e3b","#71518b","#177987")):
        z,f=templates[day]
        axes[0].plot(phase,np.sqrt(2)*(basis@unit(z)).real,color=c,lw=1.3,
                     ls="--" if day==dates[0] else "-",label=f"{day[5:]} · {f/1000:.3f} kHz")
    axes[0].set(title="同一个采集编号：TC2 CH1",ylabel="相对幅值（无量纲）",xlabel="周期内相位（0–1）")
    axes[0].legend(frameon=False,fontsize=8)
    summaries=[]
    for ax,co in zip(axes[1:],("TC1","TC2")):
        g=tests[tests.cohort==co].groupby(["day","ch"]).own_shape_distance.median().unstack()
        g=g.reindex(columns=[i for i in range(1,13) if co!="TC2" or i!=8])
        im=ax.imshow(g.to_numpy(),aspect="auto",vmin=0,vmax=.44,cmap="YlGnBu")
        ax.set(xticks=np.arange(len(g.columns)),xticklabels=g.columns,yticks=np.arange(len(g)),
               yticklabels=[s[5:] for s in g.index],xlabel="采集通道号",title=f"{co}：同道距跨日模板的形状差")
        summaries.append(g.stack().rename("shape_distance").reset_index().assign(detector=co))
    fig.colorbar(im,ax=axes[1:].tolist(),label="归一化形状差（越大越不像）",shrink=.9)
    fig.suptitle("基础波形跨日变化：同道保持相似，但并非永远重合",fontsize=15)
    fig.supxlabel("左：每个日期的形状模板均去直流、对齐基频相位并归一化；右两图：每格为该日文件中位数，参考不使用该日。",fontsize=9)
    fig.savefig(DEST/"same_channel_across_days.png",dpi=165)
    plt.close(fig)
    pd.concat(summaries).to_csv(DEST/"shape_change_by_day_channel.csv",index=False,encoding="utf-8-sig")
    a,b=(unit(templates[d][0]) for d in (dates[1],dates[3]))
    weight=abs(a-b)**2
    print("TC2 CH1 Aug06 versus Nov20",np.linalg.norm(a-b),
          sorted(zip(ORDERS,(weight/weight.sum()).round(3)),key=lambda x:-x[1])[:6],flush=True)


def battery_traces():
    inv=json.loads((BATTERY/"inventory.json").read_text("utf-8"))
    edges=pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    cycles=pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    breaks=BATTERY/"three_ordinary_channels_80s/frequency_drift/phase_break_audit/boundary_events.csv"
    bad=pd.read_csv(breaks,dtype={"file_tag":str})
    fig,axes=plt.subplots(4,2,figsize=(14,8.6),sharex="col",layout="constrained")
    ylabels=("基频相对前段（Hz）","谐波模板 RMS（mV）","形状差（无量纲）","42 kHz 带内 RMS（µV）")
    for j,tag in enumerate(("150341","151237")):
        row=next(x for x in inv if x["tag"]==tag)
        specs,_,_=timing(row,edges,cycles)
        with np.load(TRACK/"tracks"/f"{tag}_ch06.npz") as z:
            t,f,c,h=z["t"],z["f"],z["c"],z["h"]
        with np.load(SPECTRA/"spectral_cache"/f"{tag}.npz") as z:
            p=z["bandpower"][:,5,1]; n=len(p)//2
            x42=np.sqrt(p[:2*n].reshape(n,2).mean(1))*1e6
            time=z["t"][:2*n].reshape(n,2).mean(1)
        _,ix=np.unique(t,return_index=True)
        assert len(ix)==len(t)
        use=(t>=2)&(t<8)
        dist=np.linalg.norm(unit(c)-unit(np.mean(c[use],axis=0)),axis=1)
        hz=np.median(f/h,axis=1); hz-=np.median(hz[use]); rms=np.linalg.norm(c,axis=1)*1e3/np.sqrt(2)
        badtimes=bad[bad.file_tag==tag].nearest_raw_block_boundary_s
        lo,hi=badtimes.min()-.15,badtimes.max()+.15
        for ax,y,tt,yl in zip(axes[:,j],(hz,rms,dist,x42),(t,t,t,time),ylabels):
            for a,b,name in specs:
                if name=="down_plateau":
                    ax.axvspan(a,b,color="#278699",alpha=.12,lw=0)
            for e in edges[edges.tag.eq(tag)].itertuples():
                ax.axvline(e.time_s,color="#547177",alpha=.37,ls="--",lw=.55)
            ax.axvspan(lo,hi,color="#c96144",alpha=.28,lw=0)
            ax.plot(tt,y,color="#176c7a",lw=.86)
            ax.set(ylabel=yl,xlim=(0,t[-1]+.1))
            ax.grid(alpha=.16)
        axes[0,j].set_title(f"{tag} · "+("纯背景，无通断" if j==0 else "前背景，后循环"))
        axes[-1,j].set_xlabel("文件内时间（s）")
        safe=(t>=2)&((t<lo)|(t>hi))
        print(tag,"CH6 safe 5–95% RMS mV",np.quantile(rms[safe],[.05,.95]),
              "shape",np.quantile(dist[safe],[.5,.95]),"join max",max(dist[(t>=lo)&(t<=hi)]),flush=True)
    fig.suptitle("同一 CH6 到底何时变｜正常慢漂、采集接缝和通断特征分开看",fontsize=15)
    fig.supxlabel("蓝底：CH8 下跳后的稳定平台；灰虚线：CH8 边沿；橙底：曾定位到 TDMS 块接缝的相位异常。不去除尖点。",fontsize=9)
    fig.savefig(DEST/"same_channel_battery_timeline.png",dpi=170)
    plt.close(fig)


def pump_trace():
    data=pd.read_csv(DEST/"pump_shape_probe.csv",dtype={"record":str,"case":str})
    key="20261111225746"
    d=data[(data.record==key)&(data.ch==6)]
    _,states=labels("2","20261111",np.array([]),120)
    colors={"STOP":"#77746f","RUN50":"#45858c","RUN30":"#b75f3d"}
    names={"STOP":"停机","RUN50":"50 Hz","RUN30":"30 Hz"}
    fig,axes=plt.subplots(3,1,figsize=(12.5,5.6),sharex=True,layout="constrained")
    for ax,column,yl in zip(axes,("hz","template_rms_mv","distance"),
                           ("基频相对起点（Hz）","模板 RMS（mV）","到停机模板的形状差")):
        for a,b,state in states:
            ax.axvspan(a,b,color=colors[state],alpha=.13,lw=0)
            if ax is axes[0]:
                ax.text((a+b)/2,.94,names[state],transform=ax.get_xaxis_transform(),ha="center",va="top",fontsize=8)
            e=d[d.time_s.between(a,b)]
            y=e[column].to_numpy()
            if column=="hz":
                y=y-d.hz.iloc[0]
            ax.plot(e.time_s,y,"o-",color=colors[state],lw=1,ms=4)
        ax.set(ylabel=yl,xlim=(0,120))
        ax.ticklabel_format(axis="y",useOffset=False)
        ax.grid(axis="y",alpha=.18)
    axes[-1].set_xlabel("文件内时间（s）")
    fig.suptitle("11 月 11 日水泵 2 m｜CH6 原始短窗在稳定段的抽查",fontsize=15)
    fig.supxlabel("每点为原始 0.1 s 窗。颜色是操作记录的名义平台，过渡段未测，不连线。",fontsize=9)
    fig.savefig(DEST/"same_channel_pump_timeline.png",dpi=165)
    plt.close(fig)


def main():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,
                         "axes.spines.top":False,"axes.spines.right":False,"font.size":10})
    across_days()
    battery_traces()
    pump_trace()


if __name__=="__main__":
    main()
