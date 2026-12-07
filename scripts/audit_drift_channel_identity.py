"""Compare signed spectral drift, channel identity and harmonic placement."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from background_state_spectra import BANDS, OUT as SOURCE, ROOT

OUT = ROOT/"analysis/background_drift_channel_identity_20261126"
KEY = ["case","ch"]
ALL = [f"end_{k}_db" for k in BANDS]
MAIN = ALL[5:]
ORDERS = [f"h{i}" for i in range(1,22)]
MODES = ["initial_f0","initial_psd","high_only","fixed_all","fixed_main","harm_raw",
         "harm_context","harm_shape","harm_sign"]


def load():
    q = pd.read_csv(SOURCE/"power_budget.csv")
    h = pd.read_csv(SOURCE/"harmonic_endpoints.csv")
    z = h.pivot(index=KEY,columns="order",values="delta_db")
    z.columns = ORDERS
    pt = pd.read_csv(SOURCE/"frequency_power_points.csv")
    powers = [k+"_v2" for k in BANDS[5:]]
    use = np.where(pt.family=="tank_BG",pt.point==0,pt.point.isin((1,2)))
    ps = pt[use].groupby(KEY)[powers].mean()
    ps = 10*np.log10(ps.div(ps.sum(1),axis=0))
    ps.columns = [f"base{i}" for i in range(len(powers))]
    q = q.merge(z,on=KEY,validate="one_to_one").merge(ps,on=KEY,validate="one_to_one")
    b = h[h.order==1][KEY+["nominal_hz"]].rename(columns={"nominal_hz":"f0_initial"})
    q = q.merge(b,on=KEY,validate="one_to_one")
    q["common_f"] = q.groupby("case").freq_pct.transform("median")
    q["low_order_db"] = q[ORDERS[2:8]].median(axis=1)
    q["high_order_db"] = q[ORDERS[8:]].median(axis=1)
    q["tilt_db"] = q.high_order_db-q.low_order_db
    q["mid20_60_mv2"] = q.b20000_40000+q.b40000_60000
    return q,h


def matrix(d, mode):
    if mode=="initial_f0":
        return (100*np.log(d.f0_initial/d.f0_initial.median())).to_numpy()[:,None]
    if mode=="initial_psd":
        return d[[c for c in d if c.startswith("base")]].to_numpy()
    if mode in ("fixed_all","fixed_main"):
        return d[ALL if mode=="fixed_all" else MAIN].to_numpy()
    if mode=="high_only":
        a = d.end_high_db.to_numpy()[:,None]
        return a/max(np.median(abs(a)),1e-12)
    a = d[ORDERS].to_numpy()
    if mode=="harm_raw":
        return a
    if d.common_f.iat[0]>.05:
        a = -a
    norm = np.linalg.norm(a,axis=1,keepdims=True)
    if mode=="harm_context":
        return a/max(np.median(norm),1e-12)
    if mode=="harm_sign":
        return np.sign(a)
    if mode=="harm_shape":
        return a/np.maximum(norm,1e-12)
    raise ValueError(mode)


def evaluate(train,test,protocol):
    ch = sorted(set.intersection(*(set(g.ch) for _,g in pd.concat([train,test]).groupby("case"))))
    assert len(ch)>=7
    tr = {k:g[g.ch.isin(ch)].sort_values("ch") for k,g in train.groupby("case")}
    te = {k:g[g.ch.isin(ch)].sort_values("ch") for k,g in test.groupby("case")}
    assert not set(tr).intersection(te)
    rows=[]
    for mode in MODES:
        tmpl=np.median(np.stack([matrix(g,mode) for g in tr.values()]),axis=0)
        for key,g in te.items():
            dist=cdist(matrix(g,mode),tmpl)
            y=dist.argmin(1)
            i,j=linear_sum_assignment(dist)
            assert np.array_equal(i,np.arange(len(ch)))
            for k,c in enumerate(ch):
                rows.append(dict(protocol=protocol,mode=mode,case=key,family=g.family.iat[0],
                      device=g.device.iat[0],day=g.day.iat[0],candidate_n=len(ch),n_train=len(tr),
                      common_f=g.common_f.iat[0],ch=c,independent=ch[y[k]],assignment=ch[j[k]]))
    return rows


def trials(q):
    out=[]
    long=q[q.family.isin(("pump_STOP","battery_BG"))]
    t1=q[q.family.eq("tank_BG")&q.device.eq("TC1")]
    t2=q[q.family.eq("tank_BG")&q.device.eq("TC2")]
    for name,g,split in [("TC2_long_file",long,"case"),("TC2_long_day",long,"day"),
                         ("TC1_tank_day",t1,"day"),("TC2_tank_day",t2,"day")]:
        for key,test in g.groupby(split):
            out+=evaluate(g[g[split]!=key],test,name)
    out+=evaluate(long,t2,"TC2_long_to_tank")
    out+=evaluate(t2,long,"TC2_tank_to_long")
    out+=evaluate(t1,q[q.family.eq("sjq_BG")],"TC1_tank_to_sjq")
    return pd.DataFrame(out)


def summaries(q,h):
    cols=["common_f","dc_uv","end_high_db","mid20_60_mv2","end_b60000_80000_db",
          "low_order_db","high_order_db","tilt_db"]
    d=q.groupby(["case","device","family","day"])[cols].median().reset_index()
    d["f_class"]=np.select([d.common_f<-.05,d.common_f>.05],["down","up"],default="small")
    r=q[q.family.isin(("pump_STOP","battery_BG"))].copy()
    r["high_db_per_pct"]=r.end_high_db/-r.common_f
    z=h[h.family.isin(("pump_STOP","battery_BG"))&h.order.eq(9)]
    r=r.merge(z[KEY+["nominal_hz"]],on=KEY,validate="one_to_one")
    r["high_rank"]=r.groupby("case").end_high_db.rank(ascending=False)
    a=r.groupby("ch").agg(high_db=("end_high_db","median"),
        high_db_per_pct=("high_db_per_pct","median"),high_rank=("high_rank","median"),
        high_rank_min=("high_rank","min"),high_rank_max=("high_rank","max"),
        h9_hz=("nominal_hz","median"),h9_db=("h9","median"),h9_up=("h9",lambda x:(x>0).sum()),
        tilt_db=("tilt_db","median")).reset_index()
    return d,r,a


def projected_freq(p, center):
    ix=np.floor(center/5000).astype(int)
    return np.bincount(ix.ravel(),weights=np.broadcast_to(p,ix.shape).ravel(),minlength=40)/len(ix)


def spectrum_projection(long):
    """Place measured starting harmonics on the frequency grid, then test drift predictions."""
    rows=[]
    for case,g in long.groupby("case"):
        train=long[long.case!=case]
        coef=train[ORDERS].div(-train.common_f,axis=0)
        by_ch=coef.groupby(train.ch).median()
        common=coef.median()
        with np.load(SOURCE/"cache"/(case+".npz")) as z:
            ps=z["orders"];f=z["x"][:,:,0];total=z["fine"][10:30].sum(-1).mean(0);ch=z["ch"]
        late=slice(len(ps)//10*10-20,len(ps)//10*10)
        for j,c in enumerate(ch):
            ep=ps[10:30,j].mean(0)
            old=f[10:30,j,None]*np.arange(1,22)
            new=f[late,j,None]*np.arange(1,22)
            before=projected_freq(ep,old)
            u=-g.common_f.iat[0]
            models={"shift":ep,"shift_common_order":ep*10**(common.to_numpy()*u/10),
                    "shift_channel_order":ep*10**(by_ch.loc[c].to_numpy()*u/10),
                    "shift_measured_order":ps[late,j].mean(0)}
            for name,v in models.items():
                for k,y in enumerate(100*(projected_freq(v,new)-before)/total[j]):
                    rows.append(dict(case=case,ch=c,model=name,lo_khz=k*5,pred_pct=y))
    measured=pd.read_csv(SOURCE/"endpoint_5khz.csv")[KEY+["lo_khz","total_pct"]]
    get=pd.DataFrame(rows).merge(measured,on=KEY+["lo_khz"],validate="many_to_one")
    scores=[]
    for (name,key),g in get.groupby(["model","case"]):
        for scale in ("5k","20k"):
            p=g[g.lo_khz.ge(20)&g.lo_khz.lt(80)].copy()
            if scale=="20k":
                p=p.groupby(["ch",p.lo_khz//20])[["pred_pct","total_pct"]].sum()
            error=p.pred_pct-p.total_pct
            scores.append(dict(case=key,model=name,scale=scale,
                error_ratio=np.sqrt(np.sum(error**2)/np.sum(p.total_pct**2)),
                sign_agreement=np.mean(np.sign(p.pred_pct)==np.sign(p.total_pct))))
    return get,pd.DataFrame(scores)


def plots(long,d,trials):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(2,2,figsize=(14,8),layout="constrained")
    a=long.groupby("ch")[ORDERS].median()
    f=long.groupby("ch")[MAIN].median()
    for n,(z,title) in enumerate([(f,"固定频带功率变化"),(a,"跟随基频的阶次功率变化")]):
        lim=np.quantile(abs(z),.96)
        im=ax[0,n].imshow(z,aspect="auto",vmin=-lim,vmax=lim,cmap="RdBu_r")
        ax[0,n].set(yticks=range(len(z)),yticklabels=[f"CH{i:02d}" for i in z.index],title=title)
        if n==0:
            ax[0,n].set(xticks=range(len(f.columns)),xticklabels=[k.replace("end_b","").replace("_db","")
                         .replace("000","").replace("_","–") for k in f.columns],xlabel="kHz")
            ax[0,n].tick_params(axis="x",labelrotation=25)
        else:
            ax[0,n].set(xticks=np.arange(0,21,2),xticklabels=np.arange(1,22,2),xlabel="谐波阶次")
        fig.colorbar(im,ax=ax[0,n],label="末段相对初段功率 (dB)",extend="both")
    for (dev,fam),g in d.groupby(["device","family"]):
        ax[1,0].scatter(g.common_f,g.tilt_db,label=f"{dev} {fam}",s=35)
    ax[1,0].axvline(0,color=".6",lw=.7);ax[1,0].axhline(0,color=".6",lw=.7)
    ax[1,0].set(xlabel="共同基频变化 (%)",ylabel="高低阶变化差 (dB)",title="方向：共同模式及其反转")
    ax[1,0].legend(fontsize=8,ncol=2)
    use=["initial_f0","initial_psd","fixed_main","harm_shape","harm_context"]
    names=["起始基频","起始谱形","固定带变化","阶次形状","阶次形状+强弱"]
    tasks=["TC2_long_file","TC2_long_day","TC1_tank_day","TC2_tank_day","TC2_long_to_tank"]
    x=trials.assign(ok=trials.ch.eq(trials.independent)).groupby(["protocol","mode"]).ok.mean().unstack()
    for i,(m,n) in enumerate(zip(use,names)):
        ax[1,1].bar(np.arange(len(tasks))+(i-2)*.15,x.loc[tasks,m]*100,width=.14,label=n)
    ax[1,1].set(xticks=np.arange(len(tasks)),xticklabels=[chr(10).join(k) for k in
        [("TC2长背景","留文件"),("TC2长背景","留日期"),("TC1水塔","留日期"),
         ("TC2水塔","留日期"),("TC2长背景","→ 水塔")]],
        ylabel="匿名最近模板正确率 (%)",title="留出后还能否认通道？")
    ax[1,1].axhline(100/7,color=".5",lw=.7,ls=":")
    ax[1,1].legend(fontsize=8,ncol=3,loc="upper center",bbox_to_anchor=(.5,-.16))
    fig.suptitle("背景谱功率漂移与通道：频率、阶次、方向及匿名识别")
    fig.savefig(OUT/"channel_drift_fingerprint.png",dpi=150)
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    q,h=load()
    t=trials(q)
    d,long,ch=summaries(q,h)
    proj,scores=spectrum_projection(long)
    summary=t.assign(ok=t.ch.eq(t.independent),one=t.ch.eq(t.assignment)).groupby(["protocol","mode"]).agg(
        tested=("ok","size"),correct=("ok","sum"),one_to_one=("one","sum"),episodes=("case","nunique")).reset_index()
    for name,data in (("episode_direction",d),("channel_responses",q),("tc2_channel_strength",ch),
                      ("channel_trials",t),("channel_accuracy",summary),("harmonic_projection",proj),
                      ("harmonic_projection_scores",scores)):
        data.to_csv(OUT/(name+".csv"),index=False,encoding="utf-8-sig")
    plots(long,d,t)


if __name__=="__main__":
    main()
