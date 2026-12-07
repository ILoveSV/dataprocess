"""Pair acquisition clocks and summarize continuous movement and fixed controls."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from scipy.stats import spearmanr

from scan_floor5_20261203 import ROOT, OUT
from score_lateral_20261203 import feat, summarize, template


def load(r):
    p=OUT/"cache"/(r.file+".pkl")
    return pd.read_pickle(p) if p.exists() else pd.DataFrame()


def pairs(d):
    for (session,kind,label),g in d.groupby(["session","kind","label"]):
        a=g[g.device.eq("TC1")]
        b=g[g.device.eq("TC2")]
        if a.empty or b.empty:
            continue
        cost=np.abs((a.start.astype("int64").to_numpy()[:,None]-
                     b.start.astype("int64").to_numpy()[None,:])/1e9)
        ii,jj=linear_sum_assignment(cost)
        for i,j in zip(ii,jj):
            if cost[i,j]<12:
                yield a.iloc[i],b.iloc[j]


def timecurves(a,b):
    da,db=load(a),load(b)
    if da.empty or db.empty:
        return None
    offset=(a.start-b.start).total_seconds()
    da=da.assign(t=da.t+offset)
    return da,db,offset


def motion(d):
    q=list(pairs(d[d.kind.eq("continuous")]))
    fig,axs=plt.subplots(len(q),3,figsize=(13,2.05*len(q)),layout="constrained",squeeze=False)
    stats=[]
    for row,(a,b) in enumerate(q):
        got=timecurves(a,b)
        if got is None:
            continue
        x,y,dt=got
        sig=[]
        for j,(z,r) in enumerate([(x,a),(y,b)]):
            ax=axs[row,j]
            for ch in [6,8,12]:
                t=z[z.ch.eq(ch)]
                ax.plot(t.t,t.line*1e6,lw=.8,label=f"CH{ch}")
            ax.set(yscale="log",ylim=(2,30000),xlim=(0,35),title=f"{r.device} · {a.label} · {r.file[8:14]}")
            ax.legend(fontsize=6,ncol=3)
            u=z[(z.ch.ne(8))&z.t.between(0,35)].pivot(index="t",columns="ch",values="line")
            ref=z[(z.ch.ne(8))].groupby("ch").line.quantile(.15)
            sig.append((u/(ref+1e-12)).quantile(.75,axis=1))
            T=z[z.ch.ne(8)].groupby("ch")
            pt=T.line.quantile(.95).nlargest(3)
            stats.append(dict(file=r.file,device=r.device,label=a.label,start_delta_s=dt,
                              top_ordinary=";".join(f"{k}:{v*1e6:.0f}" for k,v in pt.items()),
                              max_rms_mv=1000*T.rms.max().max(),min_v=T.minimum.min().min(),
                              max_neg_occ=T.neg_occ.max().max(),max_pos_occ=T.pos_occ.max().max()))
        t=np.arange(max(z.index.min() for z in sig),min(z.index.max() for z in sig),.1)
        p=[np.interp(t,z.index,z.rolling(9,center=True,min_periods=2).median().bfill().ffill()) for z in sig]
        rho=spearmanr(*p).statistic
        r=axs[row,2]
        for j,z in enumerate(p):
            r.plot(t,20*np.log10(z),lw=1,label=f"TC{j+1}")
        r.set(xlim=(0,35),title=f"普通道窄带变化 · ρ={rho:.2f}",ylabel="相对低分位 (dB)")
        r.legend(fontsize=6)
        for a in axs[row]:
            a.grid(alpha=.14);a.tick_params(labelsize=7)
        for v in stats[-2:]:
            v["rho"]=rho
    for a in axs[-1]:
        a.set_xlabel("按文件头对齐的时间 (s)，以 TC2 起点为零")
    fig.savefig(OUT/"continuous_motion.png",dpi=135)
    p=pd.DataFrame(stats)
    p.to_csv(OUT/"continuous_motion.csv",index=False,encoding="utf-8-sig")
    print(p.round(2).to_string(index=False))


def group_summary(d):
    rows=[]
    for r in d.itertuples():
        q=load(r)
        if q.empty:
            continue
        for ch,z in q.groupby("ch"):
            a=z[z.t.between(1,3)]
            b=z[z.t.between(5.5,7.7)]
            c=z[z.t.between(11,13)]
            rows.append(dict(file=r.file,device=r.device,session=r.session,kind=r.kind,label=r.label,
                             ch=ch,pre_uv=a.line.median()*1e6,mid_uv=b.line.median()*1e6,
                             post_uv=c.line.median()*1e6,line95_uv=z.line.quantile(.95)*1e6,
                             rms95_mv=z.rms.quantile(.95)*1e3,max_rms_mv=z.rms.max()*1e3,
                             min_v=z.minimum.min(),max_neg_occ=z.neg_occ.max(),max_pos_occ=z.pos_occ.max()))
    a=pd.DataFrame(rows)
    a.to_csv(OUT/"group_features.csv",index=False,encoding="utf-8-sig")
    print("counts",a.groupby(["session","device","kind"]).file.nunique().to_string())
    print(a[a.ch.isin([6,8])&a.kind.eq("static")].groupby(["session","device","label","ch"])[
        ["pre_uv","mid_uv","post_uv"]].median().round(1).to_string())
    print("any volt excursion",a.assign(hit=(a.max_neg_occ>0)|(a.max_pos_occ>0)).groupby(
        ["session","device","kind"]).hit.sum())
    fig,axs=plt.subplots(2,2,figsize=(11,6),layout="constrained")
    s=a[a.kind.eq("static")].copy()
    s["position"]=s.label.str.rstrip("m").astype(int)
    for i,sess in enumerate(("AM16","PM20")):
        for j,dev in enumerate(("TC1","TC2")):
            ax=axs[i,j]
            v=s[s.device.eq(dev)&s.session.eq(sess)]
            for n,c in [(6,"#406a8a"),(8,"#b8613b"),(12,"#267c68")]:
                g=v[v.ch.eq(n)]
                ax.scatter(g.position+.065*(n-8),g.mid_uv,label=f"CH{n}",s=14,color=c,alpha=.55)
                h=g.groupby("position").mid_uv.median()
                ax.plot(h.index+.065*(n-8),h,color=c,lw=1)
            ax.set(title=f"{sess} · {dev}",xlabel="横向坐标 (m)",ylabel="中段 42.2 kHz 带内 RMS (µV)",yscale="log")
            ax.grid(alpha=.14);ax.legend(fontsize=8)
    fig.savefig(OUT/"static_both_receivers.png",dpi=145)


def smu():
    rows=[]
    fig,axs=plt.subplots(2,3,figsize=(11,5),layout="constrained")
    for ax,p in zip(axs.flat,sorted(ROOT.rglob("*.csv"))):
        y=pd.read_csv(p).dropna(subset=["CH1 Time","CH1 Current"]).sort_values("CH1 Time")
        t=y["CH1 Time"].to_numpy()
        a=y["CH1 Current"].to_numpy()*1e9
        z=pd.Series(a,index=pd.to_timedelta(t,unit="s")).rolling("500ms").median()
        ax.plot(t,z,lw=.9)
        ax.set(title=f"{p.parent.name}/{p.name}",xlabel="文件相对时间 (s)",ylabel="电流 (nA)")
        rows.append((str(p),t[-1]-t[0],np.median(np.diff(t))*1000,np.median(a),
                     *np.quantile(z,[.05,.95])))
    axs.flat[-1].axis("off")
    fig.savefig(OUT/"source_meter.png",dpi=135)
    tab=pd.DataFrame(rows,columns=["path","duration_s","dt_ms","median_na","smooth_p05","smooth_p95"])
    tab.to_csv(OUT/"source_meter.csv",index=False,encoding="utf-8-sig")
    print(tab.drop(columns="path").round(3))


def proximity(d):
    q=d[d.session.eq("PM20") & (d.kind.eq("continuous") |
        (d.kind.eq("background")&d.label.str.contains(">",regex=False)))]
    rows=[]
    fig,axs=plt.subplots(2,2,figsize=(11.5,6.4),layout="constrained",sharey=False)
    for r in q.itertuples():
        z=load(r)
        if z.empty:
            continue
        for k,t in z.groupby("ch"):
            a=t[t.t.between(3,6)].line.median()*1e6
            b=t[t.t.between(t.t.max()-4,t.t.max()-1)].line.median()*1e6
            rows.append(dict(file=r.file,device=r.device,kind=r.kind,label=r.label,ch=k,
                             begin_uv=a,end_uv=b,delta_db=20*np.log10(b/a),
                             max_negative_occ=t.neg_occ.max(),max_positive_occ=t.pos_occ.max(),
                             rms95_mv=t.rms.quantile(.95)*1e3))
        for i,k in enumerate((6,8) if r.device=="TC2" else (5,6)):
            t=z[z.ch.eq(k)]
            x=t.line.rolling(11,center=True,min_periods=3).median()*1e6
            c="#207c6d" if r.label.endswith(">0") else "#ac5e35"
            lab=("背景移动" if r.kind=="background" else "向 0 m" if r.label.endswith(">0") else "离开 0 m")
            ax=axs[int(r.device=="TC2"),i]
            ax.plot(t.t,x,color=c if r.kind=="continuous" else "#646870",
                    ls="-" if r.kind=="continuous" else "--",lw=1.15,label=lab,alpha=.67)
            ax.set(yscale="log",xlabel="该设备记录时间 (s)",ylabel="42.20–42.26 kHz RMS (µV)",
                   title=f"{r.device} CH{k} · 连续移动与移动背景")
    for ax in axs.flat:
        hh,ll=ax.get_legend_handles_labels()
        unique=dict(zip(ll,hh))
        ax.legend(unique.values(),unique.keys(),fontsize=8)
        ax.grid(alpha=.15)
    fig.savefig(OUT/"continuous_approach_depart.png",dpi=145)
    m=pd.DataFrame(rows)
    m.to_csv(OUT/"continuous_approach_depart.csv",index=False,encoding="utf-8-sig")
    print(m[m.ch.eq(8)&m.device.eq("TC2")][
        ["kind","label","file","begin_uv","end_uv","delta_db"]].round(2).to_string(index=False))


def static(d):
    out=[]
    modes={"CH8":["line","band1"],"ordinary":["line"],"array":["line"]}
    for session,c in d[d.kind.eq("static")].groupby("session"):
        rr=list(pairs(c))
        if any(not (OUT/"cache"/(r.file+".pkl")).exists() for p in rr for r in p):
            continue
        rows=[]
        for a,b in rr:
            x,y,dt=timecurves(a,b)
            # Limit the response segment to time supported by both TDMS files.
            pre=[]; mid=[]
            for t in (x,y):
                pre_t=t[t.t.between(max(1,dt+.15),3.9)]
                mid_t=t[t.t.between(5.6,7.6)]
                pre.append(pre_t.groupby("ch")[["line","band1"]].median())
                mid.append(mid_t.groupby("ch")[["line","band1"]].median())
            if any(v.empty for v in pre+mid):
                continue
            rows.append((a.file,b.file,int(a.label[:-1]),pre,mid))
        yy=np.array([r[2] for r in rows])
        if len(np.unique(yy))<2:
            continue
        for chosen,jj in [("TC1",[0]),("TC2",[1]),("both",[0,1])]:
            for mode,cols in modes.items():
                if mode=="CH8" and chosen!="TC2":
                    continue
                for region in ("pre","absolute","delta"):
                    allx=[]
                    sel=[8] if mode=="CH8" else list(range(1,13)) if mode=="array" else [i for i in range(1,13) if i!=8]
                    for _,_,_,pre,mid in rows:
                        v=[]
                        for j in jj:
                            z=pre[j] if region=="pre" else mid[j] if region=="absolute" else mid[j]/pre[j]
                            v.extend(20*np.log10(z.loc[sel,cols].to_numpy().ravel()))
                        allx.append(v)
                    x=np.asarray(allx)
                    for j,row in enumerate(rows):
                        keep=np.arange(len(yy))!=j
                        label=template(x[keep],yy[keep],x[j])[0]
                        out.append((session,chosen,mode,region,*row[:2],row[2],label))
    s=pd.DataFrame(out,columns=["session","device","mode","region","tc1","tc2","label","pred"])
    s.to_csv(OUT/"static_paired_holdout.csv",index=False,encoding="utf-8-sig")
    if len(s):
        print(s.assign(ok=s.label.eq(s.pred)).groupby(["session","device","mode","region"]).ok.agg(["size","sum"]))
    single=[]
    for (session,device),z in d[d.kind.eq("static")].groupby(["session","device"]):
        y=z.label.str.rstrip("m").astype(int).to_numpy()
        v=[]
        for r in z.itertuples():
            q=load(r)
            if q.empty:
                break
            a=summarize(q,1,3)
            b=summarize(q,5.6,7.6)
            v.append([a,b,b/a])
        if len(v)!=len(y):
            continue
        for mode in ("CH8","ordinary line"):
            for j,region in enumerate(("pre","absolute","delta")):
                x=np.array([feat(20*np.log10(q[j]),mode) for q in v])
                for i,r in enumerate(z.itertuples()):
                    keep=np.arange(len(y))!=i
                    pred=template(x[keep],y[keep],x[i])[0]
                    single.append((session,device,r.file,mode,region,y[i],pred))
    pd.DataFrame(single,columns=["session","device","file","mode","region","label","pred"]).to_csv(
        OUT/"static_single_holdout.csv",index=False,encoding="utf-8-sig")


def compare_occupancy(d):
    fig,axes=plt.subplots(2,2,figsize=(10.8,6),layout="constrained")
    for i,k in enumerate(("periodic","continuous")):
        se="AM16" if i==0 else "PM20"
        a,b=next((a,b) for a,b in pairs(d[d.session.eq(se)&d.kind.eq(k)])
                 if (a.label=="-2>2" if i==0 else a.label=="0>-3"))
        pair=timecurves(a,b)
        for ax,z,dev in zip(axes[i],pair[:2],("TC1","TC2")):
            q=z.pivot(index="ch",columns="t",values="neg_occ")
            im=ax.imshow(q,aspect="auto",origin="lower",vmin=0,vmax=.8,cmap="magma",
                         extent=(q.columns.min(),q.columns.max(),.5,12.5))
            ax.set(xlim=(0,105 if i==0 else 33),yticks=(1,4,7,8,12),
                   xlabel="相对 TC2 文件起点 (s)",ylabel="通道",
                   title=f"{se} · {k} · {dev} · {a.label}")
    fig.suptitle("相对各文件首秒参考下探超过 0.5 V 的 0.1 s 窗占时比例（同色标）")
    fig.colorbar(im,ax=axes,label="下探占时",shrink=.8)
    fig.savefig(OUT/"dual_receiver_dip_occupancy.png",dpi=150)


if __name__=="__main__":
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    d=pd.read_csv(OUT/"inventory.csv",parse_dates=["start"])
    p=pd.DataFrame([(a.file,b.file,a.session,a.kind,a.label,(a.start-b.start).total_seconds())
                    for a,b in pairs(d)],columns=["tc1","tc2","session","kind","label","tc1_minus_tc2_s"])
    p.to_csv(OUT/"pairing.csv",index=False,encoding="utf-8-sig")
    motion(d)
    group_summary(d)
    smu()
    proximity(d)
    static(d)
    compare_occupancy(d)
