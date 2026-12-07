"""Compare whole-record static location validation and exploratory moving replay."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.preprocessing import RobustScaler

from analyze_lateral_20261203 import OUT

COLS=["line","low","band1","band2","band3","rms"]
ORD=[i for i in range(1,13) if i!=8]


def summarize(d,start,stop):
    a=d[d.t.between(start,stop)].groupby("ch")[COLS].median()
    return a.reindex(range(1,13))


def feat(data,mode):
    if mode=="CH8":
        return data.loc[8,["line","band1"]].to_numpy()
    if mode=="ordinary line":
        return data.loc[ORD,"line"].to_numpy()
    if mode=="ordinary broad":
        return data.loc[ORD,["band1","band2","band3"]].to_numpy().ravel()
    return data["line"].to_numpy()


def template(train,labels,test):
    norm=RobustScaler(unit_variance=True).fit(train)
    x=norm.transform(train)
    y=norm.transform(np.atleast_2d(test))
    loc=np.unique(labels)
    means=np.array([np.median(x[labels==l],axis=0) for l in loc])
    dist=np.linalg.norm(y[:,None,:]-means[None,:,:],axis=2)
    return loc[dist.argmin(axis=1)]


def main():
    d=pd.read_csv(OUT/"windows.csv")
    blocks,seq,stats=[],[],[]
    for file,g in d.groupby("file"):
        loc=g["loc"].iloc[0]
        pre=summarize(g,1,3)
        if not loc.endswith("M"):
            for r in np.arange(.5,g.t.max()-.49,.5):
                b=summarize(g,r-.25,r+.249)
                seq.append((file,r,b,20*np.log10(b/pre)))
            continue
        x=summarize(g,5.6,7.6)
        after=summarize(g,11,13)
        z=20*np.log10(x/pre)
        blocks.append((file,int(loc[:-1]),z,20*np.log10(pre),20*np.log10(x)))
        for i in range(1,13):
            row=g[g.ch.eq(i)]
            stats.append(dict(file=file,loc=int(loc[:-1]),ch=i,pre_uv=pre.loc[i,"line"]*1e6,
                              mid_uv=x.loc[i,"line"]*1e6,post_uv=after.loc[i,"line"]*1e6,
                              **{k+"_db":v for k,v in z.loc[i].items()},
                              peak_negative=row.minimum.min(),peak_positive=row.maximum.max()))
    q=pd.DataFrame(stats)
    q.to_csv(OUT/"static.csv",index=False,encoding="utf-8-sig")
    print(q[q.ch.isin([6,8])].groupby(["loc","ch"])[["pre_uv","mid_uv","post_uv","line_db","band1_db"]].median().round(2))
    y=np.array([r[1] for r in blocks])
    print("static six-way")
    models=["CH8","ordinary line","ordinary broad","all line"]
    pred=[]
    for mode in models:
        for j,condition in [(2,"response relative"),(3,"pre only"),(4,"response absolute")]:
            x=np.array([feat(row[j],mode) for row in blocks])
            for k in range(len(y)):
                keep=np.arange(len(y))!=k
                v=template(x[keep],y[keep],x[k])[0]
                pred.append((mode,condition,blocks[k][0],y[k],v))
    p=pd.DataFrame(pred,columns=["mode","condition","file","y","pred"])
    p.to_csv(OUT/"static_holdout.csv",index=False,encoding="utf-8-sig")
    print(p.assign(ok=p.y==p.pred,left_ok=(p.y<=0)==(p.pred<=0),err=abs(p.y-p.pred)).groupby(
        ["mode","condition"])[["ok","left_ok","err"]].agg(["sum","mean"]).round(2))
    print("ordinary line per file",p[(p["mode"]=="ordinary line")&p.condition.eq("response relative")][["y","pred"]].to_numpy().tolist())
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(1,2,figsize=(11,4),layout="constrained")
    for a,i in zip(ax,(6,8)):
        r=q[q.ch.eq(i)]
        for x,field,c,label in [(-.12,"pre_uv","#7e8a94","前段"),(.12,"mid_uv","#168372","中段"),(0,"post_uv","#b7693b","后段")]:
            a.scatter(r["loc"]+x,r[field],color=c,label=label,s=19)
        a.set(xlabel="横向位置标签 (m)",ylabel="42.20–42.26 kHz RMS (µV)",title=f"TC2 CH{i} · 每个点一条记录",yscale="log")
        a.legend(fontsize=8);a.grid(alpha=.15)
    fig.savefig(OUT/"static_line_positions.png",dpi=160)
    fig,axes=plt.subplots(2,3,figsize=(13,6),layout="constrained")
    rr=[]
    for row,file in enumerate(sorted(set(s[0] for s in seq))):
        v=[s for s in seq if s[0]==file]
        t=[s[1] for s in v]
        g=d[d.file.eq(file)]
        aa,ab,ac=axes[row]
        for i in (6,8,9,11):
            xx=g[g.ch.eq(i)]
            aa.plot(xx.t,xx.line*1e6,lw=.8,label=f"CH{i}")
        aa.set(yscale="log",ylabel="窄带 RMS (µV)",title=f"{file[8:14]} · 窄带时序")
        aa.legend(fontsize=7,ncol=2)
        z=g[g.ch.eq(8)]
        ab.plot(z.t,(z.dc-z.baseline)*1000,color="#526b8b",lw=.9)
        ab.set(ylabel="CH8 相对电平 (mV)",title="独立于窄带的电平变化")
        for mode,c in [("CH8","#a65134"),("ordinary line","#228675")]:
            # Absolute line templates avoid using a possibly active initial segment as background.
            x=np.array([feat(b[4],mode) for b in blocks])
            test=np.array([feat(20*np.log10(s[2]),mode) for s in v])
            labels=template(x,y,test)
            ac.scatter(t,labels,s=6,label=mode,color=c,alpha=.65)
            rr.extend((file,tt,mode,pp) for tt,pp in zip(t,labels))
        ac.set(yticks=np.unique(y),ylabel="最近定点模板 (m)",title="探索性回放 · 非轨迹真值")
        ac.legend(fontsize=7)
        for a in axes[row]:
            a.set_xlabel("记录时间 (s)");a.grid(alpha=.15)
    pd.DataFrame(rr,columns=["file","t","mode","pred"]).to_csv(OUT/"moving_replay.csv",index=False,encoding="utf-8-sig")
    fig.savefig(OUT/"moving_response.png",dpi=160)


if __name__=='__main__':
    main()
