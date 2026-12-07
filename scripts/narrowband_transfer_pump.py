"""Discover pump narrowband state features on Nov 11; freeze and test Nov 12."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import ndimage, signal
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import balanced_accuracy_score, confusion_matrix

from narrowband_transfer_extract import ROOT, OUT
from analyze_20261112_pump import CASES

DEST=OUT/"pump"
F=np.arange(20001)*10.


def labels(case,date,starts,duration,guard=2):
    intervals=[]
    if date=="20261111":
        seq=["STOP","RUN50","STOP","RUN50"] if "-" in case else ["STOP","RUN50","RUN30","STOP"]
        intervals=[(30*i,30*i+(20 if i<3 else 30),s) for i,s in enumerate(seq)]
    elif case.startswith("back"):
        intervals=[(0,duration,"STOP")]
    else:
        declared,events=CASES[case]
        start,state=0,"STOP"
        for t,target in events:
            intervals.append((start,t,state))
            start,state=t+10,target
        intervals.append((start,min(declared,duration),state))
    y=np.full(len(starts),"UNKNOWN",dtype="U10")
    for a,b,s in intervals:
        y[(starts>=a+guard)&(starts+5<=b-guard)]=s
    return y,intervals


def load_nov():
    records=[]
    for date in ("20261111","20261112"):
        root=ROOT/"experiments"/f"{date}_pump"/"cache"
        for folder in sorted(root.iterdir()):
            if date=="20261111" and folder.name=="back":
                continue
            meta=json.loads((folder/"metadata.json").read_text("utf-8"))
            target=DEST/"cache"/f"{date}_{folder.name}.npz"
            if target.exists():
                with np.load(target) as z:
                    power=z["power"]; starts=z["starts"]
            else:
                with np.load(folder/"features.npz") as z:
                    p=z["epoch_psd"]
                    counts=z["epoch_counts"]
                power=ndimage.uniform_filter1d(p,size=61,axis=-1,mode="constant")[:,:,::10]*61
                starts=np.arange(len(p))*5
                keep=counts==5
                power,starts=power[keep],starts[keep]
                np.savez_compressed(target,power=power,starts=starts)
            y,intervals=labels(folder.name,date,starts,meta["duration_s"])
            reference=np.median(power[(starts>=5)&(starts<15)],axis=0)
            x=10*np.log10(np.maximum(power,1e-30)/np.maximum(reference,1e-30))
            good=np.array([not h["automatic_bad"] for h in meta["health"]])
            records.append(dict(key=f"{date}_{folder.name}",date=date,case=folder.name,meta=meta,
                                x=x,power=power,starts=starts,y=y,good=good,intervals=intervals))
            print(f"{date}_{folder.name}: full-rate archived spectra ready",flush=True)
    return records


def select(train):
    effects=[];noise=[]
    for r in train:
        run=np.char.startswith(r["y"],"RUN")
        stop=r["y"]=="STOP"
        a,b=r["x"][run],r["x"][stop]
        effects.append(np.median(a,axis=0)-np.median(b,axis=0))
        noise.append(np.sqrt((np.var(a,axis=0)+np.var(b,axis=0))/2))
    effects=np.stack(effects)
    effect=np.median(effects,axis=0)
    agreement=np.mean(np.sign(effects)==np.sign(effect),axis=0)
    spread=np.maximum(np.median(noise,axis=0),.5)
    score=abs(effect)/spread*agreement**4
    score[:,(F<40)|(F>199000)]=0
    candidates=[]
    for ch in range(12):
        peaks=signal.find_peaks(score[ch],distance=20)[0]
        for k in sorted(peaks,key=lambda k:score[ch,k],reverse=True)[:12]:
            candidates.append(dict(ch=ch+1,center_hz=F[k],index=int(k),training_score=score[ch,k],
                                   median_delta_db=effect[ch,k],same_direction_files=int(round(agreement[ch,k]*len(train))),
                                   files=len(train),ordinary=bool(all(r["good"][ch] for r in train)),
                                   threshold_db=float(np.median([np.median(r["x"][np.char.startswith(r["y"],"RUN"),ch,k]) for r in train])+
                                                      np.median([np.median(r["x"][r["y"]=="STOP",ch,k]) for r in train]))/2,
                                   direction=int(np.sign(effect[ch,k]))))
    table=pd.DataFrame(candidates).sort_values("training_score",ascending=False).reset_index(drop=True)
    table.insert(0,"rank",np.arange(1,len(table)+1))
    table.to_csv(DEST/"candidates_training_only.csv",index=False,encoding="utf-8-sig")
    np.savez_compressed(DEST/"training_discovery_map.npz",frequency_hz=F,delta_db=effect,score=score,agreement=agreement)
    return table


def assess(records,table):
    rows=[]; curves=[]; counts=[]
    def evaluation_sets(r):
        for guard in (0,2):
            truth,_=labels(r["case"],r["date"],r["starts"],r["meta"]["duration_s"],guard=guard)
            truth[r["starts"]<15]="CAL"
            yield f"guard{guard}",truth
    for c in table.itertuples():
        j,k=c.ch-1,c.index
        for r in records:
            for mask,truth in evaluation_sets(r):
                for state in ("STOP","RUN30","RUN50"):
                    use=truth==state
                    if not use.any():
                        continue
                    pred=c.direction*(r["x"][use,j,k]-c.threshold_db)>0
                    rows.append(dict(rank=c.rank,ch=c.ch,frequency_hz=c.center_hz,key=r["key"],date=r["date"],state=state,mask=mask,
                                     windows=int(use.sum()),correct=int(np.sum(pred==(state!="STOP"))),
                                     median_rms_uv=float(np.sqrt(np.median(r["power"][use,j,k]))*1e6),
                                     median_delta_db=float(np.median(r["x"][use,j,k])),good_channel=bool(r["good"][j])))
    pd.DataFrame(rows).to_csv(DEST/"candidate_state_results.csv",index=False,encoding="utf-8-sig")
    train=[r for r in records if r["date"]=="20261111"]
    for model,sub in [("ordinary",table[table.ordinary].head(12)),("CH8_diagnostic",table[table.ch==8].head(6)),("all",table.head(16))]:
        ch=sub.ch.to_numpy()-1;k=sub["index"].to_numpy()
        def features(r):
            x=r["x"][:,ch,k].copy()
            if model=="ordinary":
                x[:,~r["good"][ch]]=0
            return x
        X=np.concatenate([features(r)[r["y"]!="UNKNOWN"] for r in train])
        Y=np.concatenate([np.char.startswith(r["y"][r["y"]!="UNKNOWN"],"RUN") for r in train])
        w=np.concatenate([np.full(np.sum(r["y"]!="UNKNOWN"),1/np.sum(r["y"]!="UNKNOWN")) for r in train])
        pipe=make_pipeline(StandardScaler(),LogisticRegression(C=.1,class_weight="balanced"))
        pipe.fit(X,Y,logisticregression__sample_weight=w*len(w)/len(train))
        scaler=pipe.named_steps["standardscaler"]
        classifier=pipe.named_steps["logisticregression"]
        specification=dict(model=model,training_date="20261111",threshold=.5,
                           features=sub[["ch","center_hz","index"]].to_dict("records"),
                           scaler_mean=scaler.mean_.tolist(),scaler_scale=scaler.scale_.tolist(),
                           coefficients=classifier.coef_.tolist(),intercept=classifier.intercept_.tolist(),
                           classes=classifier.classes_.tolist(),
                           reference="Per-file median band power in [5,10) and [10,15) seconds")
        (DEST/f"model_{model}.json").write_text(json.dumps(specification,indent=2),encoding="utf-8")
        for r in records:
            prob=pipe.predict_proba(features(r))[:,1]
            pr=prob>=.5
            for mask,truth in evaluation_sets(r):
                for state in ("STOP","RUN30","RUN50"):
                    use=truth==state
                    if use.any():
                        counts.append(dict(model=model,key=r["key"],date=r["date"],state=state,mask=mask,windows=int(use.sum()),
                                           correct=int(np.sum(pr[use]==(state!="STOP")))))
            curves.extend(dict(model=model,key=r["key"],start_s=t,end_s=t+5,truth=y,score=s,predicted="RUN" if p else "STOP")
                          for t,y,s,p in zip(r["starts"],r["y"],prob,pr))
    pd.DataFrame(counts).to_csv(DEST/"model_state_results.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(curves).to_csv(DEST/"model_timeline.csv",index=False,encoding="utf-8-sig")
    manifest=[dict(key=r["key"],source=r["meta"]["source"],duration_s=r["meta"]["duration_s"],
                   excluded_from_ordinary=[i+1 for i,g in enumerate(r["good"]) if not g],
                   intervals=r["intervals"],label_source="operator_nominal_with_2s_guard") for r in records]
    (DEST/"records.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding="utf-8")


def main():
    (DEST/"cache").mkdir(parents=True,exist_ok=True)
    records=load_nov()
    table=select([r for r in records if r["date"]=="20261111"])
    assess(records,table)
    print(table.head(15).to_string(index=False),flush=True)


if __name__=="__main__":
    main()
