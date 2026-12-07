"""Exploratory CH8-referenced feature, coherence and held-file-out array search."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import signal
from sklearn.linear_model import Ridge
from sklearn.metrics import balanced_accuracy_score, roc_auc_score

from battery_20261120_extract import OUT, BANDS
from battery_20261120_stack import PRIMARY, DEST as STACK
from battery_20261120_test import sections
from battery_comb_report import timing
from battery_comb_tracking import DEST as COMB
from battery_reference_spectra import DEST

DT = .2


def detrend(t, x):
    design = np.column_stack((np.ones(len(t)), t-t.mean()))
    return x - design @ np.linalg.lstsq(design, x, rcond=None)[0]


def build_features(row):
    tag = row["tag"]
    columns, descriptors = [], []
    with np.load(OUT/"ch8_rms_stack"/"moments_1ms"/f"{tag}.npz") as z:
        mean, var = z["mean_v"], z["variance_v2"]
    n = len(mean)//200
    t = (np.arange(n)+.5)*DT
    mu, vv = [a[:n*200].reshape(n,200,12) for a in (mean,var)]

    def add(x, family, name, ch, unit):
        columns.append(x)
        descriptors.append(dict(index=len(columns)-1,feature=f"ch{ch:02d}_{name}",family=family,ch=ch,unit=unit))

    for ch in range(1,13):
        add(mu[:,:,ch-1].mean(1)*1e6,"dc","mean",ch,"uV")
        add(10*np.log10(vv[:,:,ch-1].mean(1)+mu[:,:,ch-1].var(1)),"rms","rms200",ch,"dB re V")
        add(10*np.log10(vv[:,:,ch-1].mean(1)),"rms","rms1",ch,"dB re V")
        for width in (1,5,50):
            small=mu[:,:,ch-1].reshape(n,-1,2,width).mean(-1)
            detail=small[:,:,1]-small[:,:,0]
            add(np.sqrt(np.mean(detail**2,axis=1))*1e6,"haar",f"haar{2*width}ms",ch,"uV")
    with np.load(OUT/"cache"/f"{tag}.npz") as z:
        bp=z["bp"][:2*n].reshape(n,2,12,-1).mean(1)
    for ch in range(1,13):
        for k,(lo,hi) in enumerate(BANDS[:5]):
            # Existing PSD-window power cache is unnormalised; dB changes are valid.
            add(10*np.log10(np.maximum(bp[:,ch-1,k],1e-30)),"bands",f"band{lo}_{hi}",ch,"relative dB")
    with np.load(DEST/"spectral_cache"/f"{tag}.npz") as z:
        bp=z["bandpower"][:2*n].reshape(n,2,12,2).mean(1)
    for ch in range(1,13):
        for k,name in enumerate(("50Hz","42k")):
            add(10*np.log10(np.maximum(bp[:,ch-1,k],1e-30)),"reference_bands",name,ch,"dB re V")
    for ch in PRIMARY+1:
        with np.load(COMB/"tracks"/f"{tag}_ch{ch:02d}.npz") as z:
            f,c,h=z["f"],z["c"],z["h"]
        if len(f)!=n:
            raise ValueError(f"Mismatched comb cache: {tag}")
        amplitude=np.maximum(abs(c),1e-30)
        for k,order in enumerate(h):
            add(20*np.log10(amplitude[:,k]),"comb_amp",f"H{order}_amp",ch,"dB re V")
            add(f[:,k]/order,"comb_freq",f"H{order}_freq_equiv",ch,"Hz")
            if order>1:
                relative=c[:,k]/amplitude[:,0]
                add(relative.real,"comb_shape",f"H{order}_real",ch,"relative")
                add(relative.imag,"comb_shape",f"H{order}_imag",ch,"relative")
    normalized=mu[:,:,PRIMARY]-mu[:,:,PRIMARY].mean(1,keepdims=True)
    normalized/=np.maximum(np.sqrt((normalized**2).sum(1,keepdims=True)),1e-30)
    for i in range(len(PRIMARY)):
        for j in range(i+1,len(PRIMARY)):
            add((normalized[:,:,i]*normalized[:,:,j]).sum(1),"correlation",f"pair{PRIMARY[i]+1}_{PRIMARY[j]+1}",0,"r")
    return t,np.column_stack(columns),pd.DataFrame(descriptors)


def section_records(inv,edges,cycles):
    records=[]
    meta=None
    for row in inv:
        t,x,d=build_features(row)
        if meta is not None:
            pd.testing.assert_frame_equal(meta,d)
        meta=d
        specs,_,bg_pairs=timing(row,edges,cycles)
        for state,lo,hi in sections(row["group"],row["duration_s"]):
            keep=(t-.1>=lo-1e-8)&(t+.1<=hi+1e-8)
            tt,xx=t[keep],x[keep]
            labels=np.zeros(len(tt),dtype=int)
            if state=="active":
                intervals=[(a,b,1 if s=="down_plateau" else -1) for a,b,s in specs if s!="background"]
            else:
                intervals=[z for a,b,c,d_ in bg_pairs for z in [(a,b,1),(c,d_,-1)]]
            for a,b,y in intervals:
                labels[(tt-.1>=a-1e-8)&(tt+.1<=b+1e-8)]=y
            records.append(dict(tag=row["tag"],key=f'{row["tag"]}_{state}',state=state,
                                orientation="side" if "侧面" in row["group"] else "front",
                                t=tt,x=detrend(tt,xx),raw=xx,y=labels))
        print(f'{row["tag"]}: features assembled ({x.shape[1]} columns)',flush=True)
    return records,meta


def phase_coefficient(t,x,a,b,c,polarity):
    keep=(t>=a)&(t<c)
    tt=t[keep]
    phase=np.where(tt<b,.5*(tt-a)/(b-a),.5+.5*(tt-b)/(c-b))
    if polarity>0:
        phase=(phase+.5)%1
    design=np.column_stack((np.ones(len(tt)),tt-tt.mean(),np.cos(2*np.pi*phase),np.sin(2*np.pi*phase)))
    fit=np.linalg.lstsq(design,x[keep],rcond=None)[0]
    return fit[2]-1j*fit[3]


def describe(records,meta,cycles):
    effects=[]; phase=[]
    for r in records:
        use=r["y"]!=0
        if len(np.unique(r["y"][use]))<2:
            continue
        t=r["t"][use]
        design=np.column_stack((np.ones(len(t)),t-t.mean(),r["y"][use]/2))
        effect=np.linalg.lstsq(design,r["raw"][use],rcond=None)[0][2]
        yy=detrend(t,r["y"][use,None])[:,0]
        xx=detrend(t,r["raw"][use])
        corr=(xx*yy[:,None]).sum(0)/np.maximum(np.sqrt((xx**2).sum(0)*(yy**2).sum()),1e-30)
        for d,e,co in zip(meta.to_dict("records"),effect,corr):
            effects.append(dict(tag=r["tag"],state=r["state"],orientation=r["orientation"],
                                feature=d["feature"],delta_down_minus_up=e,correlation=co))
        cs=cycles[(cycles.tag==r["tag"])&(cycles.state==r["state"])]
        coeff=[phase_coefficient(r["t"],r["raw"],z.start_s,z.mid_s,z.end_s,z.starting_polarity) for z in cs.itertuples()]
        if coeff:
            avg=np.mean(coeff,axis=0)
            for d,z in zip(meta.to_dict("records"),avg):
                phase.append(dict(tag=r["tag"],state=r["state"],feature=d["feature"],real=z.real,imag=z.imag,cycles=len(coeff)))
    effects=pd.DataFrame(effects)
    phase=pd.DataFrame(phase)
    effects.to_csv(DEST/"file_effects.csv",index=False,encoding="utf-8-sig")
    phase.to_csv(DEST/"cycle_coefficients.csv",index=False,encoding="utf-8-sig")
    summary=[]
    for d in meta.to_dict("records"):
        e=effects[effects.feature==d["feature"]]
        a=e[e.state=="active"]
        b=e[e.state=="bg"]
        if len(a)==0:
            continue
        av=a.delta_down_minus_up.to_numpy()
        bv=b.delta_down_minus_up.to_numpy()
        p=phase[(phase.feature==d["feature"])&(phase.state=="active")]
        z=p.real.to_numpy()+1j*p.imag.to_numpy()
        front=a[a.orientation=="front"].delta_down_minus_up
        side=a[a.orientation=="side"].delta_down_minus_up
        summary.append(dict(**d,median_delta=np.median(av),min_delta=av.min(),max_delta=av.max(),
                            positive_files=int((av>0).sum()),files=len(av),bg_median_delta=np.median(bv),bg_max_abs=max(abs(bv)),
                            front_median=front.median(),side_median=side.median(),
                            median_correlation=a.correlation.median(),
                            phase_consistency=abs(z.mean())**2/max(np.mean(abs(z)**2),1e-30),
                            coherent_cycle_amplitude=abs(z.mean()),phase_files=len(z)))
    pd.DataFrame(summary).to_csv(DEST/"feature_summary.csv",index=False,encoding="utf-8-sig")


def ridge_predict(train,test,indices):
    xx=np.concatenate([r["x"][r["y"]!=0][:,indices] for r in train])
    yy=np.concatenate([r["y"][r["y"]!=0] for r in train])
    weights=[]
    for r in train:
        y=r["y"][r["y"]!=0]
        weights.extend([1/(len(train)*2*np.sum(y==v)) for v in y])
    weights=np.array(weights)
    mean=np.average(xx,axis=0,weights=weights)
    sd=np.maximum(np.sqrt(np.average((xx-mean)**2,axis=0,weights=weights)),1e-10)
    model=Ridge(alpha=1,fit_intercept=True)
    model.fit((xx-mean)/sd,yy,sample_weight=weights)
    return [model.predict((r["x"][:,indices]-mean)/sd) for r in test]


def evaluate(records,meta):
    regular=meta.ch.isin(PRIMARY+1)|meta.ch.eq(0)
    families={f:meta.index[regular & meta.family.eq(f)].to_numpy() for f in meta.family.unique()}
    families["all_regular"]=meta.index[regular].to_numpy()
    families["CH8_control"]=meta.index[meta.ch.eq(8)].to_numpy()
    families["42k_only"]=meta.index[regular & meta.feature.str.endswith("_42k")].to_numpy()
    families["50Hz_only"]=meta.index[regular & meta.feature.str.endswith("_50Hz")].to_numpy()
    families["without42k"]=meta.index[regular & ~meta.feature.str.endswith("_42k")].to_numpy()
    contains_ch6=meta.ch.eq(6)|meta.feature.str.match(r"ch00_pair(?:6_[0-9]+|[0-9]+_6)$")
    families["all_without_CH6"]=meta.index[regular & ~contains_ch6].to_numpy()
    for ch in PRIMARY+1:
        families[f"CH{ch:02d}"]=meta.index[meta.ch.eq(ch)].to_numpy()
    active=[r for r in records if r["state"]=="active" and set(r["y"])>={-1,1}]
    background=[r for r in records if r["state"]=="bg" and set(r["y"])>={-1,1}]
    scores=[]; predictions=[]

    def measure(model,scheme,test,pred):
        for r,p in zip(test,pred):
            use=r["y"]!=0
            y=r["y"][use]
            s=p[use]
            scores.append(dict(model=model,scheme=scheme,tag=r["tag"],state=r["state"],orientation=r["orientation"],
                               samples=len(y),balanced_accuracy=balanced_accuracy_score(y,np.where(s>0,1,-1)),
                               auc=roc_auc_score(y,s),score_delta=s[y>0].mean()-s[y<0].mean()))
            if scheme=="held_file" and model in ("all_regular","CH8_control"):
                predictions.extend(dict(model=model,tag=r["tag"],state=r["state"],time_s=t,label=y,score=s)
                                   for t,y,s in zip(r["t"],r["y"],p))

    for name,indices in families.items():
        for r in active:
            train=[v for v in active if v["tag"]!=r["tag"]]
            measure(name,"held_file",[r],ridge_predict(train,[r],indices))
        for r in background:
            train=[v for v in active if v["tag"]!=r["tag"]]
            measure(name,"background_pseudo",[r],ridge_predict(train,[r],indices))
        for ori in ("front","side"):
            train=[r for r in active if r["orientation"]==ori]
            test=[r for r in active if r["orientation"]!=ori]
            measure(name,f"train_{ori}",test,ridge_predict(train,test,indices))
        print(f"{name}: held-file and orientation transfer complete",flush=True)
    scores=pd.DataFrame(scores)
    scores.to_csv(DEST/"classification_files.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(predictions).to_csv(DEST/"predictions.csv",index=False,encoding="utf-8-sig")
    scores.groupby(["model","scheme"]).agg(files=("tag","size"),mean_balanced_accuracy=("balanced_accuracy","mean"),
                                            median_auc=("auc","median"),mean_auc=("auc","mean"),
                                            min_auc=("auc","min"),max_auc=("auc","max")).reset_index().to_csv(
        DEST/"classification_summary.csv",index=False,encoding="utf-8-sig")


def raw_thresholds(records,meta):
    """Scalar threshold learned from other files; no test-file centering or CH8 input."""
    active=[r for r in records if r["state"]=="active" and set(r["y"])>={-1,1}]
    output=[]; predictions=[]
    for ch in list(PRIMARY+1)+[8,11]:
        j=int(meta.index[meta.feature==f"ch{ch:02d}_42k"][0])
        for r in records:
            training=[v for v in active if v["tag"]!=r["tag"]]
            high=np.median([np.median(v["raw"][v["y"]==1,j]) for v in training])
            low=np.median([np.median(v["raw"][v["y"]==-1,j]) for v in training])
            threshold=(high+low)/2
            values=r["raw"][:,j]
            use=r["y"]!=0
            pred=np.where(values>threshold,1,-1)
            output.append(dict(ch=ch,tag=r["tag"],state=r["state"],orientation=r["orientation"],
                               threshold_uv=10**(threshold/20)*1e6,
                               balanced_accuracy=balanced_accuracy_score(r["y"][use],pred[use]) if len(set(r["y"][use]))==2 else np.nan,
                               auc=roc_auc_score(r["y"][use],values[use]) if len(set(r["y"][use]))==2 else np.nan,
                               fraction_high=float(np.mean(pred==1)),windows=len(values)))
            if ch==6:
                predictions.extend(dict(tag=r["tag"],state=r["state"],time_s=t,available_s=t+.1,label=y,
                                        rms_uv=10**(v/20)*1e6,threshold_uv=10**(threshold/20)*1e6,predicted=p)
                                   for t,y,v,p in zip(r["t"],r["y"],values,pred))
    pd.DataFrame(output).to_csv(DEST/"raw_threshold_files.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(predictions).to_csv(DEST/"ch06_raw_predictions.csv",index=False,encoding="utf-8-sig")


def edge_template(inv,edges,cycles):
    """Held-file ridge template: signed edge snippets vs a 2-second offset control."""
    records=[]
    bins=np.arange(-.24,.241,.01)
    for row in inv:
        with np.load(OUT/"ch8_rms_stack"/"moments_1ms"/f'{row["tag"]}.npz') as z:
            mean,var=z["mean_v"],z["variance_v2"]
        n=len(mean)//10
        a=mean[:10*n].reshape(n,10,12)
        raw=a.mean(1)*1e6
        rms=10*np.log10(var[:10*n].reshape(n,10,12).mean(1)+a.var(1))
        _,events,_=timing(row,edges,cycles)
        for state,lo,hi in sections(row["group"],row["duration_s"]):
            rows=[];labels=[]
            for at,polarity,source in events:
                if source!=("active" if state=="active" else "background"):
                    continue
                for offset,y in ((0,1),(2,-1)):
                    times=at+offset+bins
                    if times[0]<lo or times[-1]>hi:
                        continue
                    ids=np.floor(times*100).astype(int)
                    # A signed voltage response and unsigned intensity response are separate predictors.
                    voltage=detrend(bins,raw[ids])*polarity
                    strength=detrend(bins,rms[ids])
                    rows.append(np.stack((voltage,strength),axis=-1))
                    labels.append(y)
            if rows and set(labels)=={-1,1}:
                records.append(dict(tag=row["tag"],state=state,orientation="side" if "侧面" in row["group"] else "front",
                                    x=np.stack(rows),y=np.array(labels)))
    summary=[]
    for name,channels in [("array",PRIMARY),("CH8_control",[7])]+[(f"CH{i+1:02d}",[i]) for i in PRIMARY]:
        subset=[dict(r,x=r["x"][:,:,channels,:].reshape(len(r["x"]),-1)) for r in records]
        for r in subset:
            train=[v for v in subset if v["state"]=="active" and v["tag"]!=r["tag"]]
            s,=ridge_predict(train,[r],np.arange(r["x"].shape[1]))
            summary.append(dict(model=name,tag=r["tag"],state=r["state"],orientation=r["orientation"],
                                snippets=len(s),auc=roc_auc_score(r["y"],s),
                                balanced_accuracy=balanced_accuracy_score(r["y"],np.where(s>0,1,-1))))
    pd.DataFrame(summary).to_csv(DEST/"edge_template_files.csv",index=False,encoding="utf-8-sig")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-only",action="store_true")
    parser.add_argument("--raw-root",type=Path)
    parser.add_argument("--validate-raw",action="store_true")
    args=parser.parse_args()
    DEST.mkdir(exist_ok=True)
    if not args.report_only:
        inv=json.loads((OUT/"inventory.json").read_text("utf-8"))
        edges=pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
        cycles=pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
        from battery_reference_spectra import extract
        (DEST/"spectral_cache").mkdir(exist_ok=True)
        checks={r["tag"]:r["qc"] for r in json.loads((OUT/"ch8_rms_stack"/"preflight.json").read_text("utf-8"))}
        for row in inv:
            extract(row,checks,edges,cycles,args.raw_root)
        records,meta=section_records(inv,edges,cycles)
        meta.to_csv(DEST/"feature_dictionary.csv",index=False,encoding="utf-8-sig")
        describe(records,meta,cycles)
        evaluate(records,meta)
        raw_thresholds(records,meta)
        edge_template(inv,edges,cycles)
        if args.validate_raw:
            from battery_reference_validate import main as validate_raw
            validate_raw()
    from battery_reference_report import report
    report()


if __name__=="__main__":
    main()
