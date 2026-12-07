"""Create evidence tables, validation checks and a compact M/A/W audit figure."""
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np
import pandas as pd

from evaluate_maw_systematic import array, causal_features, threshold, write
from maw_audit_inputs import OUT, maw


def read(name, **kwargs):
    return pd.read_csv(OUT/name,low_memory=False,**kwargs)


def verified_examples(inv):
    # Explicitly report known diagnostic examples separately from unknown-condition alerts.
    g=inv[inv.id.isin(["20261111100844","20261110212920","20261110212744","20261110143603"])]
    rows=[]
    for x in g.itertuples():
        m,r,y,ok=array(x)
        for sec in (5,10):
            for start in range(0,len(m)//10-sec+1,sec):
                for ch,(M,A,W) in enumerate(maw(m[start*10:(start+sec)*10],r[start*10:(start+sec)*10]),1):
                    rows.append(dict(id=x.id,start_s=start,end_s=start+sec,channel=ch,eligible=ok[ch-1],M=M,A=A,W=W))
    write(rows,"case_studies_window_metrics.csv")


def common_runtime():
    d=read("background_runtime_windows.csv.gz",dtype={"day":str,"id":str})
    primary=d[d.trial.eq("MAW") & d.assessed].copy()
    keys=["id","day","device","family","role","truth","end_s"]
    n=primary.groupby(keys).reference_mode.nunique()
    summary=[]
    two=primary[primary.reference_mode.ne("family_history")]
    both=two.join(two.groupby(keys).reference_mode.nunique().rename("n"),on=keys).query("n==2")
    all_three=primary.join(n.rename("n"),on=keys).query("n==3")
    for common,keep in (("available",primary),("all_three_common",all_three),("device_and_prefix_common",both)):
        for (mode,role),g in keep.groupby(["reference_mode","role"]):
            errors=g.reject if role!="nominal_on" else g.accept
            summary.append(dict(comparison=common,reference_mode=mode,role=role,n=len(g),records=g.id.nunique(),
                                errors=int(errors.sum()),rate=errors.mean()))
    write(summary,"runtime_common_comparison.csv")

    # Align M/A/W choices on identical quiet/active windows. Test labels set this diagnostic cutoff.
    out=[]
    for (mode,day,dev),g in d[d.assessed].groupby(["reference_mode","day","device"]):
        for trial,v in g.groupby("trial"):
            bg=v[v.role.eq("blank")]
            target=v[v.role.eq("nominal_on")]
            if bg.empty or target.empty:
                continue
            vcut=threshold(bg.score)
            out.append(dict(mode=mode,day=day,device=dev,trial=trial,null_n=len(bg),null_reject=int(bg.score.gt(vcut).sum()),
                            active_n=len(target),active_reject=int(target.score.gt(vcut).sum()),cut=vcut))
    write(out,"runtime_matched_false_alarm_diagnostic.csv")


def boundary_tables():
    p=read("pump_scores.csv",dtype={"day":str})
    q=p.copy()
    q["hit"]=q.tp/q.p; q["false"]=q.fp/q.n
    write(q.groupby(["protocol","variant"]).agg(days=("day","size"),tp=("tp","sum"),p=("p","sum"),
        fp=("fp","sum"),n=("n","sum"),mean_unit_ba=("balanced_unit","mean"),mean_auc=("auc","mean"),
        mean_day_hit=("hit","mean"),mean_day_false=("false","mean")).reset_index(),"pump_aggregate.csv")
    wide=q.pivot(index=["protocol","device","day"],columns="variant",values=["hit","false","balanced_unit","auc"])
    rows=[]
    for (protocol,dev,day),a in wide.iterrows():
        rows.append(dict(protocol=protocol,device=dev,day=day,delta_sensitivity=a.hit.band_plus_MAW-a.hit.band,
                         delta_false_positive=a.false.band_plus_MAW-a.false.band,
                         delta_balanced_unit=a.balanced_unit.band_plus_MAW-a.balanced_unit.band,
                         delta_auc=a.auc.band_plus_MAW-a.auc.band))
    write(rows,"pump_paired_day_effect.csv")


def plot(inv):
    plt.rcParams.update({"font.family":"Microsoft YaHei","font.size":10,"axes.unicode_minus":False})
    fig,ax=plt.subplots(2,2,figsize=(12.7,7.7),layout="constrained")
    tab=read("background_pair_differences.csv")
    orders=["within_record","same_group","cross_day_family"]
    colors=["#12736b","#bf6330","#315889"]
    aa=ax[0,0]
    for i,(mode,color) in enumerate(zip(orders,colors)):
        z=tab[tab["mode"].eq(mode)].delta_M_uv.dropna()
        vals=np.sort(z)
        aa.step(np.maximum(vals,.05),np.arange(1,len(z)+1)/len(z),color=color,
                label=["同文件相邻片段","同组不同文件","同类跨日/可能换布置"][i])
    aa.set(xscale="log",xlabel="同通道 M 差值的阵列中位数 (µV)",ylabel="累计比例",
           title="A. 背景差别随比较层级增加"); aa.legend(fontsize=9)
    pp=read("pump_scores.csv",dtype={"day":str})
    pp=pp[pp.protocol.eq("matched_test_5pct_diagnostic")]
    aa=ax[0,1]
    labels=[]
    for j,(name,g) in enumerate(pp.groupby(["device","day"])):
        labels.append(name[0]+" "+name[1][4:6]+"."+name[1][6:])
        zz=g.set_index("variant")
        aa.plot(np.arange(3)*.19+j-.19,zz.loc[["band","MAW","band_plus_MAW"],"tp"]
                /zz.loc[["band","MAW","band_plus_MAW"],"p"]*100,color=".68",lw=.65,zorder=1)
        for ix,var in enumerate(["band","MAW","band_plus_MAW"]):
            aa.scatter(j+(ix-1)*.19,100*zz.loc[var,"tp"]/zz.loc[var,"p"],color=colors[ix],
                       label=["去梳带功率","仅 M/A/W","融合"][ix] if j==0 else None,s=23,zorder=2)
    aa.set(xticks=range(len(labels)),xticklabels=labels,ylabel="运行窗检出 (%)",
           title="B. 水泵：逐日留出，同日匹配低误报")
    aa.tick_params(axis="x",rotation=34);aa.legend(fontsize=8,loc="lower left")
    q=read("runtime_common_comparison.csv").query("comparison=='device_and_prefix_common'")
    aa=ax[1,0]
    for j,(label,g) in enumerate(q.groupby("reference_mode")):
        vals=g.set_index("role").reindex(["blank","nominal_off","nominal_on"])
        bars=aa.bar(np.arange(3)+(j-.5)*.26,vals.rate*100,.26,color=colors[j],
                    label="仅历史" if label=="device_history" else "已知静段+历史")
        aa.bar_label(bars,[f"{v*100:.1f}" for v in vals.rate],fontsize=8,padding=2)
    aa.set(xticks=np.arange(3),xticklabels=["空白误拒","名义关闭误拒","名义开启却被接纳"],
           ylabel="比例 (%)",ylim=(0,105),title="C. 背景相容不是目标阴性")
    aa.legend(fontsize=8)
    aa=ax[1,1]
    j=inv[inv.id.eq("20261111100844")]
    if not j.empty:
        m,r,_,_=array(next(j.itertuples()))
        t=(np.arange(len(r))+.5)/10
        aa.plot(t,r[:,8]*1e3,color=colors[0],lw=.8)
        aa.axvline(8,ls="--",color=colors[1],lw=1)
        aa.set(xlabel="采集时间 (s)",ylabel="CH9 · 0.1 s 窗内 RMS (mV)",
               title="D. 真空白也可能出现 W 抬升")
    for a in ax.flat:
        a.grid(axis="y",alpha=.24)
    fig.suptitle("M/A/W 系统验证：背景质量、跨日迁移与目标识别不是同一件事",fontsize=14)
    fig.savefig(OUT/"maw_main_evidence.png",dpi=160)
    plt.close(fig)


def verify(inv):
    rng=np.random.default_rng(20261202)
    x=rng.normal(size=(10,100,12))+np.arange(10)[:,None,None]*.07+5
    m,r=x.mean(1),x.std(1)
    g=maw(m,r)
    np.testing.assert_allclose(g[:,0],x.mean(axis=(0,1)),atol=1e-13)
    np.testing.assert_allclose(g[:,1],x.reshape(-1,12).std(0),atol=1e-13)
    np.testing.assert_allclose(g[:,2],r.std(0,ddof=1),atol=1e-13)
    m,r,y,ok=array(next(inv[inv.family.eq("sea30")].itertuples()))
    start=causal_features(m,r,y,ok)
    end=causal_features(m[:60],r[:60],y[:60],ok)
    for a,b in zip(start,end):
        assert a[:2]==b[:2]
        np.testing.assert_equal(a[2],b[2])
    assert inv.id.is_unique
    for f in inv.itertuples():
        _,_,truth,_=array(f)
        if f.blank:
            assert (truth==0).all()
    q=read("pump_prediction_windows.csv")
    assert not q.duplicated(["detector","date","file","center_s","variant"]).any()
    assert q.groupby(["detector","date","file","center_s"]).variant.nunique().eq(q.variant.nunique()).all()
    z=read("background_runtime_windows.csv.gz")
    assert (z[z.assessed].n_fit>=3).all() and (z[z.assessed].n_cal>=2).all()
    assert not z[z.assessed].duplicated(["id","end_s","trial","reference_mode"]).any()
    print("M/A/W identities, prefix invariance, unique acquisitions, common pump windows, and score coverage verified.")


if __name__=="__main__":
    inv=read("voltage_manifest.csv",dtype={"id":str,"day":str})
    common_runtime()
    boundary_tables()
    verified_examples(inv)
    verify(inv)
    plot(inv)
