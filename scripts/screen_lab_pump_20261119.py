"""Screen interpretable features on two dated lab pump sessions, by acquisition."""
import json
from itertools import combinations
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from nptdms import TdmsFile
from analyze_20261112_pump import OLD, OUT as NEW, COMMON, CASES, IDS, STAGES, NAMES, BANDS
from analyze_20261111_pump import CONFIRMED
from screen_lab_tank_20261119 import OUT

COH = ["coh_"+s for s in ("4_100","100_1000","1000_20000","20000_80000","80000_199900")]
LINES = ["ch8_"+str(f) for f in (4000,8000,12000)]
GOODLINES = ["common_line_"+str(f) for f in (4000,8000,12000)]
PAIRCOLS = [f"coh_pair_{i}_{j}" for i,j in combinations(COMMON,2)]
FAMILIES = {
    "time": ["dc_uv","rms","diff","sub","dispersion"],
    "lf_power": ["line30","line50","line100","low5_100","b100_1k"],
    "hf_power": ["b1_20k","b20_80k","b80_200k","carrier4k","carrier8k","carrier12k","near100k"],
    "haar_lag": ["haar100ms","haar500ms","lag100ms"],
    "coherence_all": COH, "coherence_high":[COH[-1]], "ch8_lines":LINES,
    "coh_ch8":[COH[-1],*LINES],
    "common_fusion":[COH[-1],"b80_200k","haar500ms","diff"],
    "common_narrow":GOODLINES, "pair_pattern":PAIRCOLS,
    "pair_narrow":[*PAIRCOLS,*GOODLINES],
}


def label(t, duration, events, guard):
    last, s = 0, "STOP"
    for at, target in events:
        if t >= last+(guard if last else 0) and t+5 <= at-guard:
            return s
        last, s = at+10, target
    return s if t>=last+(guard if last else 0) and t+5<=duration else "EXCLUDE"


def blocks(root, case, pairs):
    p = root/"cache"/case
    m = json.loads((p/"metadata.json").read_text())
    src = Path(m["source"])
    with TdmsFile.open(src) as f:
        channels = f.groups()[0].channels()
        assert src.stat().st_size == m["bytes"] and len(channels[0]) == m["sample_count"]
        assert [c.name for c in channels] == m["channels"] and "1B5105D" in channels[0].name
    with np.load(p/"features.npz") as z:
        rms,dc,diff,sub = [z[k] for k in ("broadband_rms","slow_mean","difference_rms","subkhz_rms")]
        flat,bad = z["second_flat"],z["second_bad"]
        init = slice(50,150)
        r0 = np.median(rms[init],axis=0)
        b0 = np.median(dc[init],axis=0)
        healthy = ((r0>1e-8)&(r0<4*np.median(r0))&(abs(b0-np.median(b0))<.5)
                   &(flat[5:15].max(0)<.95)&(bad[5:15].max(0)==0))
        ids = np.array([i-1 for i in COMMON if healthy[i-1]])
        assert len(ids)>=3
        bp = z["bandpower"]
        ep = z["epoch_psd"]
        n = len(bp)//5
        cp = np.stack([ep[:n,7,f-2:f+3].sum(axis=1) for f in (4000,8000,12000)],axis=1)
        gp = np.stack([np.median(ep[:n,ids,f-2:f+3].sum(axis=2),axis=1)
                       for f in (4000,8000,12000)],axis=1)
        del ep
    pairs = pairs[(pairs.case==case)&pairs.ch1.isin(ids+1)&pairs.ch2.isin(ids+1)]
    c = pairs.groupby(["epoch_start_s","band"]).median_coherence.median().unstack()
    pc = pairs[pairs.band=="80000_199900"].pivot(index="epoch_start_s",columns=["ch1","ch2"],
                                                  values="median_coherence")
    assert len(c)==n and (pairs.groupby(["epoch_start_s","band"]).size()==len(ids)*(len(ids)-1)//2).all()
    rows = []
    for j in range(n):
        t = j*5
        k = slice(t*10,(t+5)*10)
        v = dc[k][:,ids]
        row = dict(dc_uv=np.median(np.median(v,axis=0)-b0[ids])*1e6,
                   rms=np.median(np.median(rms[k][:,ids],axis=0)),diff=np.median(np.median(diff[k][:,ids],axis=0)),
                   sub=np.median(np.median(sub[k][:,ids],axis=0)),dispersion=np.median(np.std(v,axis=0)))
        for step,name in ((1,"haar100ms"),(5,"haar500ms")):
            a = v.reshape(-1,2,step,len(ids)).mean(axis=2)
            row[name]=np.median(np.mean(abs(a[:,1]-a[:,0]),axis=0))
        v = v-v.mean(axis=0)
        row["lag100ms"]=np.median((v[:-1]*v[1:]).sum(0)/np.maximum((v*v).sum(0),1e-20))
        row.update(zip(LINES,cp[j]))
        row.update(zip(GOODLINES,gp[j]))
        row.update({f"coh_pair_{i}_{l}":v_ for (i,l),v_ in pc.loc[t].items()})
        row.update(zip(BANDS,np.median(bp[t:t+5,ids,:].mean(axis=0),axis=0)))
        row.update({"coh_"+k_:v_ for k_,v_ in c.loc[t].items()})
        rows.append(row)
    x = pd.DataFrame(rows,index=np.arange(n)*5)
    assert np.isfinite(x).all().all()
    ref = x.loc[[5,10]].median()
    y = x.copy()
    for col in x:
        if col.startswith("coh_") or col in ("lag100ms","dc_uv"):
            y[col] = x[col]-ref[col]
        else:
            factor=20 if col in ["rms","sub","diff","dispersion","haar100ms","haar500ms"] else 10
            y[col]=factor*np.log10(np.maximum(x[col],1e-30)/max(ref[col],1e-30))
    y["start_s"]=x.index
    y["rms_raw_mv"]=1000*x.rms
    y["coh_raw"]=x[COH[-1]]
    y["usable"]=[bool((flat[t:t+5,ids]<.95).all() and (bad[t:t+5,ids]==0).all()) for t in x.index]
    y["ch8_basic_valid"]=[bool((flat[t:t+5,7]<.95).all() and (bad[t:t+5,7]==0).all()) for t in x.index]
    y["ch8_baseline_qc"]=healthy[7]
    y["common_channels"]=";".join(map(str,ids+1))
    new = root==NEW
    back = case.startswith("back")
    if new:
        duration, events = CASES.get(case,(m["duration_s"],[]))
    else:
        duration=120
        events=[(20+30*i,NAMES[s]) for i,s in enumerate(STAGES["-" in case][1:])]
    for guard in (0,2):
        y["label"+str(guard)] = [label(t,min(duration,m["duration_s"]),events,guard)
                                 if t>=15 else "CAL" for t in x.index]
    return y.assign(case=case, date="1112" if new else "1111", control=back,
                    source=str(src),filename=src.name)


def classify(d):
    predictions=[]
    for task in ("run","speed"):
        allowed=["STOP","RUN50","RUN30"] if task=="run" else ["RUN30","RUN50"]
        labels=d.label0.replace({"RUN30":"RUN","RUN50":"RUN"}) if task=="run" else d.label0
        for split,training,testing in [
            ("1111_LOFO_"+c,(d.date=="1111")&(d.case!=c),(d.date=="1111")&(d.case==c)) for c in IDS
        ]+[("1112_replay",d.date=="1111",d.date=="1112"),
           ("1112_certain_train",(d.date=="1111")&d.case.isin(CONFIRMED),d.date=="1112")]:
            for family, cols in FAMILIES.items():
                ok=d.usable & d[cols].notna().all(axis=1) & (d.ch8_basic_valid if any(col in LINES for col in cols) else True)
                train=training & ok & d.label0.isin(allowed)
                test=testing & ok & (d.start_s>=15)
                model=make_pipeline(StandardScaler(),LogisticRegression(C=.1,class_weight="balanced",max_iter=1000))
                model.fit(d.loc[train,cols],labels[train])
                pred=model.predict(d.loc[test,cols])
                f=d.loc[test,["case","date","start_s","label0","label2","control"]].copy()
                f=f.assign(split=split,family=family,task=task,pred=pred)
                predictions.append(f)
    out=pd.concat(predictions,ignore_index=True)
    out.to_csv(OUT/"pump_predictions.csv",index=False)
    rows=[]
    for guard in (0,2):
        z=out.assign(true=out["label"+str(guard)])
        z.loc[z.task.eq("run"),"true"]=z.loc[z.task.eq("run"),"true"].replace({"RUN50":"RUN","RUN30":"RUN"})
        z=z[z.true.isin(["STOP","RUN"]) & z.task.eq("run") | z.true.isin(["RUN50","RUN30"]) & z.task.eq("speed")].copy()
        z["ok"]=z.pred==z.true
        z["split"]=z.split.str.replace(r"1111_LOFO_.*","1111_LOFO",regex=True)
        for name,part in [("all",z),("scheduled",z[~z.control]),("control",z[z.control])]:
            a=part.groupby(["split","family","task","true"]).ok.agg(["count","sum"]).reset_index()
            rows.append(a.assign(guard=guard,subset=name))
    pd.concat(rows).to_csv(OUT/"pump_scores.csv",index=False)


def run():
    OUT.mkdir(parents=True,exist_ok=True)
    data=[]
    for root,cases in ((OLD,IDS),(NEW,[*CASES,"back2","back3","back4"])):
        pairs=pd.read_csv(root/"coherence_pairs_5s.csv")
        for case in cases:
            data.append(blocks(root,case,pairs))
            print("Pump",case,flush=True)
    d=pd.concat(data,ignore_index=True)
    d.to_csv(OUT/"pump_windows.csv",index=False)
    cols=list(dict.fromkeys(c for a in FAMILIES.values() for c in a))
    contrasts=[]
    for (day,case),g in d[d.usable].groupby(["date","case"]):
        for col in cols:
            if g.control.all():
                v=g.loc[g.start_s>=15,col]
                contrasts.append(dict(date=day,case=case,feature=col,kind="STOP late-early",
                                      delta=v.iloc[-3:].median()-v.iloc[:3].median()))
            else:
                run=g.loc[g.label0.isin(["RUN30","RUN50"]),col]
                stop=g.loc[g.label0.eq("STOP"),col]
                contrasts.append(dict(date=day,case=case,feature=col,kind="RUN minus scored STOP",
                                      delta=run.median()-stop.median()))
    pd.DataFrame(contrasts).to_csv(OUT/"pump_file_contrasts.csv",index=False)
    classify(d)


if __name__=="__main__":
    run()
