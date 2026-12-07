"""Evaluate fixed M/A/W definitions on whole-acquisition splits and causal windows."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import RobustScaler

from maw_audit_inputs import AN, FLOORS, ORD, OUT, PUMP, log_features, maw


def write(d,name):
    pd.DataFrame(d).to_csv(OUT/name,index=False,encoding="utf-8-sig")


def array(row):
    with np.load(OUT/"voltage_windows"/f"{row.id}.npz") as z:
        return z["m"],z["r"],z["truth"],z["ok"]


def reference(z):
    med=np.nanmedian(z,axis=0)
    mad=1.4826*np.nanmedian(abs(z-med[None,...]),axis=0)
    return med,np.maximum(mad,FLOORS)


def zs(x,ref):
    loc,scale=ref
    return abs(x-loc)/scale


def score(x,ref,dims):
    z=zs(x,ref)[...,ORD,:][...,list(dims)]
    available=np.isfinite(z).any(axis=-1).sum(axis=-1)
    z=np.max(np.where(np.isfinite(z),z,-np.inf),axis=-1)
    # Two channels required to call an array departure; per-channel data also retained.
    top=np.sort(z,axis=-1)[...,-2]
    return np.where(available>=4,top,np.nan)


def threshold(x,alpha=.05):
    x=np.asarray(x)
    x=x[np.isfinite(x)]
    return np.quantile(x,1-alpha,method="higher") if len(x) else np.nan


def group_family(f):
    return "sea_battery" if f.startswith("sea") or f=="battery20" else ("tank" if f.startswith("tank") else f)


def causal_features(m,r,y,ok,anchor=None):
    """The label is used only for selecting scored windows, never for a feature."""
    ref=log_features(maw(m[anchor],r[anchor])) if anchor is not None else None
    rows=[]
    for a in range(0,len(m)-9,10):
        z=log_features(maw(m[a:a+10],r[a:a+10]))
        if ref is not None:
            if a<30:
                continue
            z=z-ref
        z[~ok]=np.nan
        truth=y[a] if np.all(y[a:a+10]==y[a]) else -1
        rows.append(((a+10)/10,truth,z))
    return rows


def background_runtime(inventory):
    meta=inventory.assign(model_family=inventory.family.map(group_family))
    series={}
    for row in meta.itertuples():
        m,r,y,ok=array(row)
        if row.blank or row.active_s:
            raw=causal_features(m,r,y,ok)
            k=np.arange(len(y))
            a=(k>=10)&(k<28)
            # A deployment caller would explicitly provide a known quiet 1.0-2.8 s segment.
            have=len(y)>=28 and np.all(y[a]==0)
            rel=causal_features(m,r,y,ok,a) if have else []
            series[row.id]=(raw,rel)
    predicted=[]
    for dev,pool in meta[meta.id.isin(series)].groupby("device"):
        for day,test in pool.groupby("day"):
            for mode in ("device_history","family_history","prefix_plus_device_history"):
                rel=mode.startswith("prefix")
                families=sorted(test.model_family.unique()) if mode=="family_history" else ("all",)
                for family in families:
                    train=pool[pool.blank & pool.day.ne(day)]
                    tst=test
                    if family!="all":
                        train=train[train.model_family.eq(family)]
                        tst=test[test.model_family.eq(family)]
                    day_list=sorted(train.day.unique())
                    if len(day_list)<2:
                        fit=cal=train.iloc[:0]
                    else:
                        fit=train[train.day.isin(day_list[::2])]
                        cal=train[train.day.isin(day_list[1::2])]
                    fid=[k for k in fit.id if series[k][rel]]
                    cid=[k for k in cal.id if series[k][rel]]
                    checks=[]
                    if len(fid)>=3 and len(cid)>=2:
                        centers=np.stack([np.nanmedian(np.stack([z for _,_,z in series[k][rel]]),axis=0) for k in fid])
                        base=reference(centers) if not rel else (
                            np.zeros_like(centers[0]), np.maximum(np.nanmedian(abs(centers),axis=0)*1.4826,FLOORS))
                        checks=np.stack([z for k in cid for _,_,z in series[k][rel]])
                    for trial,dims in (("M",(0,)),("A",(1,)),("W",(2,)),("MA",(0,1)),("MAW",(0,1,2))):
                        cut=threshold(score(checks,base,dims)) if len(checks) else np.nan
                        for row in tst.itertuples():
                            data=[(t,y,z) for t,y,z in series[row.id][rel] if y>=0]
                            if data and np.isfinite(cut):
                                val=score(np.stack([d[2] for d in data]),base,dims)
                            else:
                                val=np.full(len(data),np.nan)
                            if not data:
                                predicted.append(dict(id=row.id,day=day,device=dev,family=row.family,
                                    model_family=row.model_family,role="prefix_unavailable",truth=-1,end_s=np.nan,
                                    trial=trial,reference_mode=mode,score=np.nan,cut=cut,n_fit=len(fid),n_cal=len(cid)))
                            for (t,y,_),v in zip(data,val):
                                predicted.append(dict(id=row.id,day=day,device=dev,family=row.family,
                                    model_family=row.model_family,role="blank" if row.blank else ("nominal_on" if y else "nominal_off"),
                                    truth=y,end_s=t,trial=trial,reference_mode=mode,score=v,cut=cut,n_fit=len(fid),n_cal=len(cid)))
    r=pd.DataFrame(predicted)
    r["assessed"]=r.score.notna()
    r["reject"]=r.score>r.cut
    r["accept"]=r.assessed&~r.reject
    r.to_csv(OUT/"background_runtime_windows.csv.gz",index=False,compression="gzip")
    report=(r.groupby(["device","trial","reference_mode","model_family","family","role"],dropna=False)
              .agg(windows=("truth",lambda x:(x>=0).sum()),records=("id","nunique"),
                   assessed=("assessed","sum"),reject=("reject","sum"),accept=("accept","sum")).reset_index())
    write(report,"background_runtime_summary.csv")


def background(inventory):
    blanks=inventory[inventory.blank].copy().reset_index(drop=True)
    feat, desc, lengths, chunks = [], [], [], {}
    for row in blanks.itertuples():
        m,r,y,ok=array(row)
        # Raw counts remain in the manifest even if the record is too short for this comparison.
        n=min(len(m),int(round(row.background_s*10)))
        for sec in (5,10):
            if n<sec*10:
                continue
            f=maw(m[:sec*10],r[:sec*10]); f[~ok]=np.nan
            if sec==5:
                feat.append((row.id,log_features(f)))
                stride=sec*10
                at=np.arange(n//stride)*stride
                chunks[row.id]=np.stack([log_features(maw(m[a:a+stride],r[a:a+stride])) for a in at])
                chunks[row.id][:,~ok]=np.nan
            for ch,values in enumerate(f,1):
                desc.append(dict(id=row.id,device=row.device,day=row.day,family=row.family,
                                 role=row.bg_role,group=row.group,seconds=sec,channel=ch,
                                 M=values[0],A=values[1],W=values[2],eligible=bool(ok[ch-1])))
        lengths.append(dict(id=row.id,segments_5s=n//50,segments_10s=n//100))
    wr=pd.DataFrame(desc)
    write(wr,"background_file_channel.csv")
    write(lengths,"background_lengths.csv")
    long=wr.melt(id_vars=[c for c in wr.columns if c not in ("M","A","W")],
                 value_vars=["M","A","W"],var_name="metric",value_name="value")
    s=(long[long.eligible].groupby(["seconds","device","day","family","role","group","channel","metric"])
       .value.agg(n="count",mean="mean",s1="std",median="median",lo="min",hi="max").reset_index())
    write(s,"background_repeatability_by_group.csv")
    sel=s[s.n.ge(2)]
    write(sel.groupby(["seconds","device","family","role","metric"]).s1.agg(groups_channels="size",median="median",min="min",max="max").reset_index(),
          "background_repeatability_summary.csv")
    # Within-record split variability vs same-setting file-to-file differences and cross-day in same family.
    blank_meta=blanks.set_index("id",drop=False)
    feat=dict(feat)
    pairs=[]
    for key,f in feat.items():
        row=blank_meta.loc[key]
        same=blanks[(blanks.device==row.device)&(blanks.family==row.family)&(blanks.bg_role==row.bg_role)]
        options=[("within_record",f,chunks[key][1]) for _ in range(1) if len(chunks[key])>1]
        options.extend(("same_group",f,feat[v.id]) for v in same.itertuples()
                       if v.id>key and v.group==row.group and v.day==row.day and v.id in feat)
        # Cross-day pairs compare like-labelled background within the same family, not isolated date effects.
        options.extend(("cross_day_family",f,feat[v.id]) for v in same.itertuples()
                       if v.id>key and v.day!=row.day and v.id in feat)
        for mode,a,b in options:
            d=np.nanmedian(abs(a[ORD]-b[ORD]),axis=0)
            pairs.append(dict(id=key,device=row.device,family=row.family,role=row.bg_role,mode=mode,
                              delta_M_uv=d[0]*1e6,delta_A_pct=100*np.expm1(d[1]),delta_W_pct=100*np.expm1(d[2])))
    write(pairs,"background_pair_differences.csv")
    write(pd.DataFrame(pairs).groupby(["device","family","role","mode"])
          .agg(n=("id","size"),M_uv=("delta_M_uv","median"),A_pct=("delta_A_pct","median"),W_pct=("delta_W_pct","median")).reset_index(),
          "background_difference_summary.csv")

    exercises=[]
    reference_cache={}
    for label,feature_ids in (("M",(0,)),("A",(1,)),("W",(2,)),("MA",(0,1)),("MAW",(0,1,2))):
        for dev, pool in blanks[blanks.id.isin(feat)].groupby("device"):
            for day, test in pool.groupby("day"):
                for sample in test.itertuples():
                    compatible=pool.family.map(group_family).eq(group_family(sample.family))
                    matching=pool[compatible&pool.bg_role.eq(sample.bg_role)]
                    specs={
                        "device_cross_day":pool[pool.day.ne(day)],
                        "family_cross_day":matching[matching.day.ne(day)],
                        "setting_other_files":matching[matching.day.eq(day)&matching.group.eq(sample.group)&matching.id.ne(sample.id)],
                    }
                    for mode,g in specs.items():
                        n=len(g)
                        if n<3:
                            v,t=np.nan,np.nan
                        else:
                            key=(tuple(g.id),feature_ids)
                            if key not in reference_cache:
                                a=np.stack([feat[k] for k in g.id])
                                # Threshold calibrated on training-file LOO predictions only.
                                t=threshold([score(a[j],reference(np.delete(a,j,axis=0)),feature_ids) for j in range(n)])
                                reference_cache[key]=(reference(a),t)
                            ref,t=reference_cache[key]
                            v=score(feat[sample.id],ref,feature_ids)
                        exercises.append(dict(id=sample.id,device=dev,day=day,family=sample.family,
                            role=sample.bg_role,trial=label,reference_mode=mode,ref_n=n,
                            assessed=np.isfinite(v) and np.isfinite(t),score=v,threshold=t,reject=bool(v>t)))
    xx=pd.DataFrame(exercises)
    write(xx,"background_compatibility_by_file.csv")
    write(xx.groupby(["trial","reference_mode","device","family"]).agg(
        files=("id","size"),assessed=("assessed","sum"),reject=("reject","sum")).reset_index(),"background_compatibility_summary.csv")


def weights(g, unit):
    counts=g.groupby([unit,"y"]).y.transform("size")
    units=g[[unit,"y"]].drop_duplicates().groupby("y").size()
    w=1/(counts*g.y.map(units))
    return w*len(w)/w.sum()


def fit_score(train,test,columns,unit):
    scale=RobustScaler()
    x=scale.fit_transform(train[columns])
    model=LogisticRegression(C=1,max_iter=2000).fit(x,train.y,sample_weight=weights(train,unit))
    return model.predict_proba(scale.transform(test[columns]))[:,1]


def assessment(g,cut,unit):
    y=g.y.to_numpy()
    hit=g.score.to_numpy()>cut
    ok=hit==y
    new=g.assign(ok=ok)
    return dict(tp=int(sum(hit&(y==1))),p=int(sum(y==1)),fp=int(sum(hit&(y==0))),n=int(sum(y==0)),
                auc=roc_auc_score(y,g.score) if len(np.unique(y))==2 else np.nan,
                balanced_unit=new.groupby([unit,"y"]).ok.mean().groupby("y").mean().mean(),
                test_units=g[unit].nunique(), threshold=cut)


def each_fold(train,test,columns,unit,fold_unit):
    pp=fit_score(train,test,columns,unit)
    scores=[]
    # For reliable comparability, use inner out-of-fold negatives when available.
    k=train[fold_unit].nunique()
    if k>=2:
        for a,b in GroupKFold(n_splits=min(4,k)).split(train,train.y,train[fold_unit]):
            tr,va=train.iloc[a],train.iloc[b]
            if tr.y.nunique()<2:
                continue
            ss=fit_score(tr,va,columns,unit)
            scores.extend(ss[va.y.eq(0)].tolist())
    return pp,threshold(scores),len(scores)


def pump():
    w=pd.read_csv(PUMP/"array_windows.csv",dtype={"date":str}).rename(columns={"run":"y"})
    inventory=pd.read_csv(PUMP/"inventory.csv",dtype={"date":str},keep_default_na=False)
    joins=[]
    for x in inventory.itertuples():
        p=OUT/"pump_moments"/f"{x.id}.csv"
        if not p.exists():
            continue
        j=pd.read_csv(p)
        z=pd.read_csv(PUMP/"records"/f"{x.id}.csv")[["center_s","ch","state"]].drop_duplicates()
        j=j.merge(z,on=["center_s","ch"],validate="one_to_one")
        if not j.empty:
            joins.append(j.assign(file=x.file,unit=x.unit,date=x.date,condition=x.condition,
                                  reference=x.reference,device=x.detector))
    d=pd.concat(joins,ignore_index=True)
    d["cal"]=False
    dyn=d.condition.eq("DYNAMIC")
    d.loc[dyn&d.center_s.isin([7.5,12.5])&d.state.eq("STOP"),"cal"]=True
    stat=d.condition.eq("STOP")&~dyn
    fragmented=stat&d.date.eq("20260512")
    for _,g in d[fragmented].groupby("reference"):
        d.loc[g[g.file.isin(sorted(g.file.unique())[:4])].index,"cal"]=True
    for _,g in d[stat&~fragmented].groupby("file"):
        d.loc[g[g.center_s.isin(sorted(g.center_s.unique())[:2])].index,"cal"]=True
    d["ref_key"]=np.where(dyn,"dynamic|"+d.file,"static|"+d.reference)
    d[["iM","iA","iW"]]=log_features(d[["M","A","W"]].to_numpy())
    rr=d[d.cal].groupby(["ref_key","ch"])[["iM","iA","iW"]].agg(["median","count"])
    rr=rr[rr.xs("count",axis=1,level=1).ge(2).all(axis=1)].xs("median",axis=1,level=1)
    d=d.join(rr.add_suffix("0"),on=["ref_key","ch"])
    for k in "MAW":
        d["d"+k]=(d["i"+k]-d["i"+k+"0"])*(1e6 if k=="M" else 1)
        d["abs"+k]=abs(d["d"+k])
    # Use the same eligible channels for all variants; signed and unsigned changes differ.
    cols=["dM","dA","dW","absM","absA","absW"]
    gd=d[~d.cal].dropna(subset=cols).groupby(["file","center_s"])
    u=gd[cols].median().join(gd.ch.nunique().rename("n_maw")).reset_index()
    result=w.merge(u[u.n_maw.ge(2)],on=["file","center_s"],how="inner",validate="one_to_one")
    stats=w.groupby(["detector","date"]).size().rename("previous_scored").to_frame()
    stats=stats.join(result.groupby(["detector","date"]).size().rename("common_scored"),how="left")
    write(stats.reset_index(),"pump_coverage.csv")
    write(result,"pump_input_features.csv")
    pwr=[f"clean_delta_{i}" for i in range(3)]
    individual={k:["d"+k,"abs"+k] for k in "MAW"}
    modes={"band":pwr,**individual,"MAW":cols,"band_plus_MAW":pwr+cols,
           **{"band_plus_"+k:pwr+v for k,v in individual.items()},
           "band_plus_MA":pwr+individual["M"]+individual["A"]}
    rows,scored=[],[]
    for dev,pool in result.groupby("detector"):
        for day,test in pool.groupby("date"):
            train=pool[pool.date.ne(day)]
            if train.y.nunique()<2 or test.y.nunique()<2:
                continue
            for name,fields in modes.items():
                y,cut,nn=each_fold(train,test,fields,"unit","date")
                g=test.assign(score=y,variant=name,threshold_train_5pct=cut)
                scored.append(g)
                for protocol,c in (("fixed_0p5",.5),("train_5pct",cut),
                                  ("matched_test_5pct_diagnostic",threshold(y[test.y.eq(0)]))):
                    if np.isfinite(c):
                        rows.append(dict(device=dev,day=day,variant=name,protocol=protocol,inner_negative_n=nn,
                                         **assessment(g,c,"unit")))
    write(rows,"pump_scores.csv")
    write(pd.concat(scored),"pump_prediction_windows.csv")


def blocks(inventory):
    rows=[]
    old=AN/"battery_20261120/reference_search/ch06_raw_predictions.csv"
    battery=pd.read_csv(old,dtype={"tag":str})
    tank=pd.read_csv(AN/"tank_timed_20261125/array_timeline.csv")
    sea=pd.read_csv(AN/"realtime_response_v04/activity_independent_3m.csv")
    sea["id"]=sea.source.map(lambda s:Path(s).name[:14])
    for row in inventory.itertuples():
        m,r,y,ok=array(row)
        if row.family not in {"battery20","sea24","sea25","sea30","tank_fresh","tank_salt","tank_control","tank_electric"}:
            continue
        # Same labelled, non-overlapping one-second windows for every comparator.
        if row.family=="battery20":
            b=battery[battery.tag==row.id[-6:]].copy()
            b["t10"]=np.rint(b.available_s*10).astype(int)
            b=b.drop_duplicates("t10").set_index("t10").rms_uv
        else:
            b=pd.Series(dtype=float)
        if row.family.startswith("tank"):
            tank0=tank[tank.file.str.startswith(row.id)&tank.detector.eq(row.device)]
        else:
            tank0=tank.iloc[:0]
        ss=sea[sea.id.eq(row.id)]
        events=json.loads(ss.events_json.iloc[0]) if not ss.empty else None
        keep=np.asarray(ORD)[ok[ORD]]
        if len(keep)<4:
            continue
        indices=np.arange(len(y))
        parts=np.flatnonzero((y==0)&(indices>=10)&(indices<(28 if row.family.startswith("sea") else 30)))
        base=log_features(maw(m[parts],r[parts])) if len(parts)>=15 and row.family!="battery20" else None
        for a in range(0,len(m)-9,10):
            yy=y[a:a+10]
            if yy[0]<0 or not np.all(yy==yy[0]):
                continue
            if base is not None and a<30:
                continue
            v=log_features(maw(m[a:a+10],r[a:a+10]))
            delta=v-base if base is not None else v
            item=dict(id=row.id,family=row.family,device=row.device,day=row.day,group=row.group,y=int(yy[0]),
                      end_s=(a+10)/10,blank=bool(row.blank),evidence=row.evidence)
            if row.family=="battery20":
                for k,values in zip("MAW",v.T):
                    item[k]=values[5] if ok[5] else np.nan
                f=b.reindex(np.arange(a+2,a+11,2))
                item["specialized"]=np.sqrt(np.mean(f**2)) if f.notna().all() else np.nan
            else:
                for k,values in zip("MAW",delta.T):
                    item[k]=np.sort(abs(values[keep]))[-2]
                if events is not None:
                    def recent(seq):
                        return max([e["confirmed_s"] for e in seq if e["confirmed_s"]<=item["end_s"]],default=-np.inf)
                    item["activity"]=int(recent(events["starts"])>recent(events["ends"]))
                for med, q in tank0.groupby("medium"):
                    match=q[np.isclose(q.time_s,item["end_s"]-.25)]
                    if len(match)==1:
                        item["narrow_"+med]=match.score.iloc[0]
                        item["tank_split"]=match.split.iloc[0]
            rows.append(item)
    return pd.DataFrame(rows)


def comparator(inventory):
    d=blocks(inventory)
    write(d,"response_input_windows.csv")
    summary=[]; all_scores=[]
    studies=[("battery20_CH6",d[d.family.eq("battery20")].dropna(subset=["specialized"]),["specialized"])]
    for dev in ("TC1","TC2"):
        for day_set in (("sea24","sea25","sea30"),):
            q=d[d.family.isin(day_set)&d.device.eq(dev)].copy()
            studies.append((dev+"_sea_cross_day",q,["A"]))
        for med in ("fresh","salt"):
            q=d[d.family.isin(["tank_"+med,"tank_control","tank_electric"])&d.device.eq(dev)].dropna(subset=["narrow_"+med])
            studies.append((dev+"_tank_"+med,q,["narrow_"+med]))
    for label,q,b in studies:
        if q.empty or q.y.nunique()<2:
            continue
        if "_tank_" in label:
            tr=q[q.tank_split.eq("discovery")]
            te=q[q.tank_split.eq("validation")]
            splits=[("historical_split",tr,te)]
        elif label.endswith("cross_day"):
            splits=[(day,q[q.day.ne(day)],te) for day,te in q.groupby("day")]
        else:
            pos=sorted(q[q.y.eq(1)].id.unique())
            all_blank=sorted(q[q.blank].id.unique())
            assignment={k:i%min(2,len(all_blank)) for seq in (pos,all_blank) for i,k in enumerate(seq)}
            q=q[q.id.isin(assignment)].assign(split=q.id.map(assignment))
            splits=[(str(j),q[q.split.ne(j)],te) for j,te in q.groupby("split")]
        for name,tr,te in splits:
            if tr.y.nunique()<2 or te.y.nunique()<2:
                continue
            for variant,fields in {"specialized":b,"MAW":["M","A","W"],"M":["M"],"A":["A"],"W":["W"],
                                   "specialized_plus_MAW":list(dict.fromkeys(b+["M","A","W"]))}.items():
                if variant=="specialized" and b==["A"]:
                    continue
                if variant=="specialized_plus_MAW" and b==["A"]:
                    continue
                if "_tank_" in label and variant=="specialized":
                    p=te[b[0]].to_numpy()
                    cut=.5
                    nn=0
                else:
                    p,cut,nn=each_fold(tr,te,fields,"id","id")
                r=te.assign(score=p,study=label,fold=name,variant=variant)
                all_scores.append(r)
                for protocol,c in (("frozen_train",cut),("matched_test_5pct_diagnostic",threshold(p[te.y.eq(0)]))):
                    if np.isfinite(c):
                        summary.append(dict(study=label,fold=name,variant=variant,protocol=protocol,
                                            n_train_null=nn,**assessment(r,c,"id")))
    measured=d[d["activity"].notna()&d.family.eq("sea30")]
    if not measured.empty:
        for unit,g in measured.groupby("device"):
            p=g.assign(score=g.activity)
            summary.append(dict(study=unit+"_sea30_3m_activity",fold="published",variant="activity",
                                protocol="historical_rule",**assessment(p,.5,"id")))
    write(summary,"response_comparison.csv")
    write(pd.concat(all_scores,ignore_index=True),"response_prediction_windows.csv")


if __name__=="__main__":
    import argparse
    import warnings
    warnings.filterwarnings("ignore",message="All-NaN slice encountered")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=["background","runtime","response","pump"])
    args=p.parse_args()
    if args.stage=="pump":
        pump()
    else:
        inv=pd.read_csv(OUT/"voltage_manifest.csv",dtype={"id":str,"day":str})
        {"background":background,"runtime":background_runtime,"response":comparator}[args.stage](inv)
