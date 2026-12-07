"""Compare full-spectrum redistribution and test transferable background state models."""
from itertools import combinations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd

from background_state_spectra import BANDS, EDGES, H_GROUPS, H_ORDERS, OUT, gather

COLS = ["f0","dc","variance",*BANDS,*H_GROUPS]
POWER = [*BANDS,"high","total","variance"]
NUMBERS = {k:i for i,k in enumerate(POWER)}
MARKERS = dict(zip((2,3,5,6,7,9,10,12),("o","s","^","D","v","p","P","X")))
RAW_NAMES = ("TC2 停机 2 m","TC2 停机 3 m","TC2 停机 4 m","TC2 电池背景 1","TC2 电池背景 2",
             "TC1 SJQ 背景 1","TC1 SJQ 背景 2")


def db(a,b):
    return 10*np.log10(a/b)


def mean_blocks(a,n):
    return a[:len(a)//n*n].reshape(-1,n,*a.shape[1:]).mean(1)


def raw_episode(r):
    short = r["family"]=="sjq_BG"
    step = 1 if short else 5
    ref = np.arange(1,3)
    x,fine,orders = (mean_blocks(r[k],step*2) for k in ("x","fine","orders"))
    return dict(**{k:r[k] for k in ("case","family","device","day","ch")},
                time=np.arange(len(x))*step+step/2, x=x,fine=fine,orders=orders,ref=ref,
                late=np.arange(len(x)-2,len(x)) if not short else np.arange(7,9))


def tank_episode(group, records):
    a = sorted(records,key=lambda r:r["time"])
    x,fine,orders = (np.stack([r[k][4:10].mean(0) for r in a]) for k in ("x","fine","orders"))
    t = pd.DatetimeIndex([r["time"] for r in a])
    assert len(a)==5 and len({r["ch"] for r in a})==1
    return dict(case=group,family="tank_BG",device=a[0]["device"],day=a[0]["day"],ch=a[0]["ch"],
                files=[r["case"] for r in a],time=(t-t[0]).total_seconds().to_numpy()/60,
                x=x,fine=fine,orders=orders,ref=np.array([0]),late=np.array([4]))


def features(e):
    x = e["x"]
    base = x[e["ref"]].mean(0)
    bands = x[:,:,3:3+len(BANDS)]
    high = bands[:,:,EDGES[:-1]>=80000].sum(2)
    power = np.concatenate((bands,high[:,:,None],bands.sum(2)[:,:,None],x[:,:,2:3]),axis=2)
    refp = power[e["ref"]].mean(0)
    return dict(f=100*(x[:,:,0]/base[:,0]-1),dc=1e6*(x[:,:,1]-base[:,1]),
                hz=x[:,:,0],abs_power=power,p=db(power,refp),
                h=db(x[:,:,3+len(BANDS):],base[:,3+len(BANDS):]))


def table(episodes):
    rows=[]
    for e in episodes:
        v=features(e)
        for i,t in enumerate(e["time"]):
            for j,ch in enumerate(e["ch"]):
                rows.append(dict(case=e["case"],family=e["family"],device=e["device"],day=e["day"],point=i,
                    time=t,ch=ch,**{k:v[k][i,j] for k in ("f","dc","hz")},
                    **dict(zip(POWER,v["p"][i,j])),
                    **{k+"_v2":y for k,y in zip(POWER,v["abs_power"][i,j])},
                    **dict(zip(H_GROUPS,v["h"][i,j]))))
    return pd.DataFrame(rows)


def end_budget(episodes):
    rows=[]
    for e in episodes:
        x=e["x"]; b=x[e["ref"]].mean(0); a=x[e["late"]].mean(0)
        d=(a-b)*1e6
        v=features(e)
        for j,ch in enumerate(e["ch"]):
            lo,mid,hi=(d[j,3:3+len(BANDS)][m].sum() for m in
                (EDGES[:-1]<20000,(EDGES[:-1]>=20000)&(EDGES[:-1]<80000),EDGES[:-1]>=80000))
            rows.append(dict(case=e["case"],family=e["family"],device=e["device"],day=e["day"],ch=ch,
                 freq_pct=100*(a[j,0]/b[j,0]-1),dc_uv=d[j,1],
                 low_mv2=lo,mid_mv2=mid,high_mv2=hi,psd_total_mv2=lo+mid+hi,
                 variance_mv2=d[j,2],mid_offset=hi/-mid if mid<0 else np.nan,
                 **dict(zip(BANDS,d[j,3:3+len(BANDS)])),
                 **{f"end_{k}_db":z for k,z in zip(POWER,db(v["abs_power"][e["late"],j].mean(0),
                                                           v["abs_power"][e["ref"],j].mean(0)))}))
    return pd.DataFrame(rows)


def matches(td, tol, relative):
    key="f" if relative else "hz"
    rows=[]
    for (dev,ch),v in td.groupby(["device","ch"]):
        for (c1,a),(c2,b) in combinations(v.groupby("case"),2):
            distance=abs(a[key].to_numpy()[:,None]-b[key].to_numpy()[None,:])
            i,j=np.unravel_index(distance.argmin(),distance.shape)
            if distance[i,j]>tol:
                continue
            u,w=a.iloc[i],b.iloc[j]
            if relative and min(abs(u.f),abs(w.f))<.01:
                continue
            rows.append(dict(device=dev,ch=ch,case1=c1,case2=c2,family1=u.family,family2=w.family,
                f1=u[key],f2=w[key],delta=distance[i,j],window1=u.point,window2=w.point,
                high1_db=u.high if relative else 10*np.log10(u.high_v2/1e-6),
                high2_db=w.high if relative else 10*np.log10(w.high_v2/1e-6),
                high_diff_db=(w.high-u.high) if relative else db(w.high_v2,u.high_v2)))
    return pd.DataFrame(rows)


def fit_linear(x,y,w):
    xw=x*np.sqrt(w[:,None])
    return np.linalg.lstsq(xw,y*np.sqrt(w[:,None]),rcond=1e-7)[0]


def held_models(episodes, cohort, split, coarse=False):
    vals=[features(e) for e in episodes]
    # Low bands stay in the univariate audit; the latent model uses comb-bearing bands.
    k=np.flatnonzero(EDGES[:-1]>=1000)
    def band_input(v):
        if coarse:
            spectra=v["abs_power"][:,:,:len(BANDS)]
            m=[(EDGES[:-1]>=lo)&(EDGES[:-1]<hi)
               for lo,hi in [(5000,20000),(20000,60000),(60000,80000),(80000,200000)]]
            return np.stack([spectra[:,:,z].sum(2) for z in m],axis=-1)
        return v["p"][:,:,k]

    def band_features(v,e):
        b=band_input(v)
        if coarse:
            b=db(b,b[e["ref"]].mean(0))
        return b.reshape(len(b),-1)

    fields=("f","dc","band","harm")
    assert len({e["ch"] for e in episodes})==1
    mat=[[v["f"],v["dc"],band_features(v,e),v["h"].reshape(len(v["f"]),-1)]
         for v,e in zip(vals,episodes)]
    n=[x.shape[1] for x in mat[0]]
    sections=dict(zip(fields,np.split(np.arange(sum(n)),np.cumsum(n)[:-1])))
    idx=sections["f"]; idc=sections["dc"]
    power=np.r_[sections["band"],sections["harm"]]
    all_rows=[]; band_rows=[]
    for h, test in enumerate(episodes):
        label=lambda e:e[split]
        train=[i for i,e in enumerate(episodes) if label(e)!=label(test)]
        if not train:
            continue
        u=np.concatenate([np.column_stack(mat[i]) for i in train])
        v=np.column_stack(mat[h])
        w=np.concatenate([np.full(len(mat[i][0]),1/len(mat[i][0])) for i in train])
        w=w/w.sum()
        scale=np.sqrt((w[:,None]*u**2).sum(0))
        for z in sections.values():
            scale[z]=np.maximum(scale[z],max(np.median(scale[z])*.05,1e-12))*np.sqrt(len(z))
        u=u/scale
        v=v/scale
        _,s,vt=np.linalg.svd(np.sqrt(w[:,None])*u,full_matrices=False)
        preds={}
        f_train=np.concatenate([np.median(vals[i]["f"],axis=1) for i in train])[:,None]
        f_test=np.median(vals[h]["f"],axis=1)[:,None]
        time=lambda i:episodes[i]["time"][:,None]-episodes[i]["time"][episodes[i]["ref"]].mean()
        time_train=np.concatenate([time(i) for i in train])
        preds["time_linear"]=time(h)@fit_linear(time_train,u,w)
        preds["f_linear"]=f_test@fit_linear(f_train,u,w)
        a0=np.max(abs(f_train)); q1=f_train**2/a0; q2=f_test**2/a0
        preds["f_quadratic"]=np.c_[f_test,q2]@fit_linear(np.c_[f_train,q1],u,w)
        # An interpretable second coordinate derived only from training DC loadings.
        dc_mode=np.linalg.svd(np.sqrt(w[:,None])*u[:,idc],full_matrices=False)[2][0]
        preds["f_plus_dc"]=np.c_[f_test,v[:,idc]@dc_mode]@fit_linear(np.c_[f_train,u[:,idc]@dc_mode],u,w)
        for rank in (1,2,3):
            a=vt[:rank]
            preds[f"pca{rank}_all"]=(v@a.T)@a
            use=np.r_[idx,idc]
            # Small fixed ridge penalty for estimating scores from a subset of features.
            l=a[:,use]
            preds[f"pca{rank}_from_f_dc"]=v[:,use]@l.T@np.linalg.solve(l@l.T+.01*np.eye(rank),a)
        for name,pred in preds.items():
            for block,z in {**sections,"spectral":power,"all":np.arange(sum(n))}.items():
                if block=="dc" and (name=="f_plus_dc" or name.endswith("_from_f_dc")):
                    continue
                den=(v[:,z]**2).sum()
                if den==0:
                    continue
                all_rows.append(dict(cohort=cohort,split=split,spectrum="coarse" if coarse else "fixed",
                    case=test["case"],day=test["day"],family=test["family"],
                    model=name,block=block,n_train=len(train),train_pc1=s[0]**2/(s@s),train_pc2=(s[:2]@s[:2])/(s@s),
                    rrmse=np.sqrt(((pred[:,z]-v[:,z])**2).sum()/den),
                    outside_frequency_range=np.mean((f_test<min(f_train))|(f_test>max(f_train)))))
        if coarse:
            continue
        yp=np.concatenate([vals[i]["p"].reshape(len(vals[i]["f"]),-1) for i in train])
        yt=vals[h]["p"]
        for model,xx,tt in (("f_linear",f_train,f_test),("f_quadratic",np.c_[f_train,q1],np.c_[f_test,q2]),
                           ("time_linear",time_train,time(h))):
            est=(tt@fit_linear(xx,yp,w)).reshape(yt.shape)
            rm=np.sqrt(((est-yt)**2).mean(axis=(0,1)))
            null=np.sqrt((yt**2).mean(axis=(0,1)))
            for band,r,d in zip(POWER,rm,null):
                band_rows.append(dict(cohort=cohort,split=split,case=test["case"],model=model,band=band,
                                      rmse_db=r,zero_rmse_db=d,rrmse=r/max(d,1e-12)))
    return all_rows,band_rows


def labels():
    return [f"{a/1000:g}–{b/1000:g} kHz" for a,b in zip(EDGES[:-1],EDGES[1:])] + ["80–200 kHz 合计","全谱 AC"]


def scatter(tab, raw, name, title):
    raw_names={e["case"]:s for e,s in zip(raw,RAW_NAMES)}
    fig,axes=plt.subplots(4,4,figsize=(16,12),layout="constrained")
    if name=="within":
        tab=tab.assign(mark=tab.case.map(raw_names))
        color=dict(zip(RAW_NAMES,plt.get_cmap("tab10").colors))
    else:
        tab=tab.assign(mark=tab.device+" "+tab.day.str[4:])
        color=dict(zip(sorted(tab.mark.unique()),plt.get_cmap("tab10").colors))
    for ax,k,label in zip(axes.flat,POWER[:-1],labels()):
        for (mark,ch),g in tab.groupby(["mark","ch"]):
            ax.scatter(g.f,g[k],s=11,marker=MARKERS[ch],color=color[mark],alpha=.53,linewidths=.3)
        ax.axhline(0,c=".7",lw=.65);ax.axvline(0,c=".7",lw=.65)
        ax.set(title=label,xlabel="基频相对变化 (%)",ylabel="带功率变化 (dB)")
        if k in BANDS[:2]:
            ax.set_yscale("symlog",linthresh=.05)
        ax.grid(alpha=.15)
    handles=[Line2D([],[],marker="o",ls="",color=c,label=k) for k,c in color.items()]
    handles += [Line2D([],[],marker=m,ls="",color=".35",label=f"CH{ch:02}") for ch,m in MARKERS.items()]
    fig.legend(handles=handles,loc="outside lower center",ncol=8,fontsize=9)
    fig.suptitle(title,fontsize=16)
    fig.savefig(OUT/f"frequency_power_{name}.png",dpi=135)
    plt.close(fig)


def heat_examples(raw,tank):
    chosen=[(raw[0],"TC2 停泵 2 m"),(raw[3],"TC2 电池背景 1"),(raw[5],"TC1 SJQ 背景 1")]
    tc1=[r for r in tank if r["device"]=="TC1"]
    change=lambda r:np.median(features(r)["f"][-1])
    chosen.extend([(min(tc1,key=change),"TC1 水塔・基频下降组"),(max(tc1,key=change),"TC1 水塔・基频回升组")])
    fig,axs=plt.subplots(len(chosen),2,figsize=(14,15),layout="constrained")
    orders,ords=plt.subplots(1,len(chosen),figsize=(17,5),layout="constrained")
    for i,(e,title) in enumerate(chosen):
        p=e["fine"]; ref=p[e["ref"]].mean(0)
        a=np.median(db(p,ref),axis=1)
        b=np.median(100*(p-ref)/ref.sum(1)[:,None],axis=1)
        t=e["time"]
        edges=np.r_[t[0]-(t[1]-t[0])/2,(t[:-1]+t[1:])/2,t[-1]+(t[-1]-t[-2])/2]
        y="跨文件经过时间 (min)" if e["family"]=="tank_BG" else "记录内时间 (s)"
        for ax,z,unit in zip(axs[i],(a,b),("本频段相对变化 (dB)","初始全谱功率的百分比 (%)")):
            bound=max(np.quantile(abs(z),.975),1e-6)
            im=ax.pcolormesh(np.arange(201),edges,z,cmap="RdBu_r",vmin=-bound,vmax=bound,shading="flat")
            fig.colorbar(im,ax=ax,label=unit,extend="both")
            ax.set(title=title,xlabel="频率 (kHz)，每格 1 kHz",ylabel=y)
        px=e["orders"]; q=np.median(db(px,px[e["ref"]].mean(0)),axis=1)
        bound=max(np.quantile(abs(q),.98),1e-5)
        im=ords[i].pcolormesh(np.arange(.5,22),edges,q,cmap="RdBu_r",vmin=-bound,vmax=bound,shading="flat")
        orders.colorbar(im,ax=ords[i],label="谐波功率变化 (dB)",extend="both")
        ords[i].set(title=title,xlabel="跟踪谐波阶次",ylabel=y,xticks=[1,5,10,15,21])
    fig.suptitle("全频谱功率变化｜左：相对本频段；右：相对全谱的实际贡献",fontsize=15)
    orders.suptitle("跟着通道基频移动积分：避免把谱峰位移直接看成幅值变化",fontsize=14)
    fig.savefig(OUT/"spectrum_redistribution.png",dpi=140)
    orders.savefig(OUT/"harmonic_redistribution.png",dpi=142)
    plt.close(fig);plt.close(orders)


def model_plot(model):
    order=["time_linear","f_linear","f_quadratic","f_plus_dc","pca1_all","pca2_all",
           "pca3_all","pca1_from_f_dc","pca2_from_f_dc","pca3_from_f_dc"]
    labels=["时间","基频","基频二次","基频+DC","1维（全量）","2维（全量）","3维（全量）",
            "1维（f+DC）","2维（f+DC）","3维（f+DC）"]
    fig,ax=plt.subplots(2,3,figsize=(14,9),sharey=True,layout="constrained")
    cohorts=(("TC2_long","case"),("TC1_tank","day"),("TC2_tank","day"))
    for row,mode in zip(ax,("fixed","coarse")):
        for a,(cohort,fold) in zip(row,cohorts):
            q=model[(model.cohort==cohort)&(model.split==fold)&(model.block=="spectral")&(model.spectrum==mode)]
            v=q.groupby("model").rrmse.median().reindex(order)
            ys=np.arange(len(order))
            a.axvline(1,ls="--",c=".5")
            for y,h in enumerate(order):
                x=q[q.model==h].rrmse
                a.scatter(x,np.full(len(x),y),s=17,alpha=.4)
                a.scatter(v[h],y,s=54,c="#204861")
            a.set(title=cohort+" | "+("留记录" if fold=="case" else "留日期")+" | "+
                  ("细分频带" if mode=="fixed" else "合并频带"),
                  xlabel="谱与谐波误差 / 不做修正的误差",yticks=ys,yticklabels=labels)
            a.grid(axis="x",alpha=.23)
    ax[0,0].invert_yaxis()
    fig.suptitle("整条记录或整日留出｜全量投影只检验压缩，不能视为预测",fontsize=14)
    fig.savefig(OUT/"state_model_holdout.png",dpi=150)
    plt.close(fig)


def endpoint_profile(raw,tank):
    rows=[]
    for e in raw+tank:
        p=e["fine"].reshape(len(e["time"]),len(e["ch"]),40,5).sum(3)
        init=p[e["ref"]].mean(0)
        late=p[e["late"]].mean(0)
        val=100*(late-init)/init.sum(1)[:,None]
        for j,ch in enumerate(e["ch"]):
            for k,z in enumerate(val[j]):
                rows.append(dict(case=e["case"],family=e["family"],device=e["device"],ch=ch,
                                 lo_khz=k*5,relative_db=db(late[j,k],init[j,k]),total_pct=z))
    d=pd.DataFrame(rows)
    c=d[d.family.isin(("pump_STOP","battery_BG"))].groupby(["case","lo_khz"]).total_pct.median().reset_index()
    fig,ax=plt.subplots(2,1,figsize=(12,6),sharex=True,layout="constrained")
    for i,((_,q),name) in enumerate(zip(c.groupby("case"),RAW_NAMES[:5])):
        ax[0].plot(q.lo_khz+2.5,q.total_pct,marker=".",lw=1,label=name)
    g=c.groupby("lo_khz").total_pct
    k=np.arange(40)*5+2.5
    ax[1].bar(k,g.agg(lambda x:(x>0).sum()),width=4,color="#a84432",label="功率增加")
    ax[1].bar(k,-g.agg(lambda x:(x<0).sum()),width=4,color="#396987",label="功率下降")
    ax[0].set(ylabel="变化 / 初始全谱功率 (%)",title="TC2 五条长背景：每 5 kHz 的首尾功率差")
    ax[1].set(xlabel="频率 (kHz)",ylabel="同方向的记录数（共 5 条）")
    for a in ax:
        a.axhline(0,c=".45",lw=.65)
        a.axvline(60,c=".5",ls=":",lw=1)
        a.legend(ncol=3,fontsize=9)
        a.grid(axis="y",alpha=.18)
    fig.savefig(OUT/"endpoint_frequency_profile.png",dpi=150)
    plt.close(fig)
    return d


def order_endpoints(episodes):
    rows=[]
    for e in episodes:
        p=e["orders"]
        ref=p[e["ref"]].mean(0)
        late=p[e["late"]].mean(0)
        f0=e["x"][e["ref"],:,0].mean(0)
        for j,ch in enumerate(e["ch"]):
            for h,power in zip(H_ORDERS,db(late[j],ref[j])):
                rows.append(dict(case=e["case"],family=e["family"],device=e["device"],ch=ch,
                                 order=h,nominal_hz=h*f0[j],delta_db=power))
    return pd.DataFrame(rows)


def main():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    raw=[]; grouped={}
    for r in gather():
        if r["family"]=="tank_BG":
            grouped.setdefault(r["group"],[]).append(r)
        else:
            raw.append(raw_episode(r))
            print(r["case"],r["family"],flush=True)
    tank=[tank_episode(g,rs) for g,rs in sorted(grouped.items())]
    assert len(raw)==7 and len(tank)==17
    points=table(raw+tank)
    model=[]; bands=[]
    for cohort,r,folds in [("TC2_long",raw[:5],("case","family")),
            *[(f"{d}_tank",[r for r in tank if r["device"]==d],("case","day")) for d in ("TC1","TC2")]]:
        for f in folds:
            a,b=held_models(r,cohort,f); model.extend(a);bands.extend(b)
            model.extend(held_models(r,cohort,f,coarse=True)[0])
    model=pd.DataFrame(model)
    for name,df in (("frequency_power_points",points),("power_budget",end_budget(raw+tank)),
                    ("absolute_frequency_matches",matches(points,1,False)),
                    ("relative_frequency_matches",matches(points,.001,True)),
                    ("state_models",model),("band_models",pd.DataFrame(bands)),
                    ("endpoint_5khz",endpoint_profile(raw,tank)),("harmonic_endpoints",order_endpoints(raw+tank))):
        df.to_csv(OUT/(name+".csv"),index=False,encoding="utf-8-sig")
    scatter(points[~points.family.eq("tank_BG")],raw,"within","记录内：基频相对变化与全频段功率")
    scatter(points[points.family.eq("tank_BG")],raw,"tank","水塔同配置跨文件：基频相对变化与全频段功率")
    heat_examples(raw,tank)
    model_plot(model)


if __name__=="__main__":
    main()
