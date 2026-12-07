"""Separate detector discovery/held-repeat screening, with native-ridge audit."""
import json
import numpy as np
import pandas as pd
from scipy import ndimage,signal
from tank_narrowband_extract import OUT
from battery_comb_tracking import interpolate
from narrowband_transfer_drift import fold_frequency,follow_ridge


def excursion(x):
    # Equal first 12 seconds for all records; scan score, not an event label.
    z=signal.detrend(x[:24],axis=0)
    z=ndimage.median_filter(z,size=(3,)+(1,)*(z.ndim-1),mode='nearest')
    return np.max(abs(z[2:22]),axis=0)


def features():
    inv=pd.read_csv(OUT/'records.csv')
    rows=[]
    for r in inv.itertuples():
        target=OUT/'cache'/(r.file+'.features.npz')
        if not target.exists():
            with np.load(r.cache) as z:
                p=z['psd'];mean=z['mean'];var=z['variance']
            band=ndimage.uniform_filter1d(p,7,axis=-1,mode='nearest')*70
            db=10*np.log10(np.maximum(band,1e-30))
            fixed=excursion(db)
            tracked=[];frequencies=[];low=[]
            for ch in range(12):
                power=p[:,ch]
                anchor=np.argmax(power[:2,400:1000].mean(0))+400
                kk=power[:,max(1,anchor-20):anchor+21].argmax(1)+max(1,anchor-20)
                f1=interpolate(power,kk)*10
                amps=[]
                for h in range(1,21):
                    expected=fold_frequency(h*f1)/10
                    positions=np.clip(np.rint(expected).astype(int)[:,None]+np.arange(-2,3),1,20000-1)
                    k=positions[np.arange(len(power)),power[np.arange(len(power))[:,None],positions].argmax(1)]
                    ix=np.clip(k[:,None]+np.arange(-3,4),0,20000)
                    amps.append(power[np.arange(len(power))[:,None],ix].sum(1)*10)
                tracked.append(np.array(amps).T)
                frequencies.append(f1)
                # Raw 0.1 s level/RMS are retained independently of the PSD investigation.
                m=mean[:120,ch];v=np.sqrt(var[:120,ch])
                mr=signal.detrend(m);vr=signal.detrend(20*np.log10(np.maximum(v,1e-30)))
                low.append([np.max(abs(mr[10:110]))*1e6,np.max(abs(vr[10:110])),
                            np.ptp(f1[:24]),np.max(abs(np.diff(m[10:110])))*1e6])
            tracked=np.stack(tracked,axis=1)
            f1=np.column_stack(frequencies)
            tracked_score=excursion(10*np.log10(np.maximum(tracked,1e-30)))
            np.savez_compressed(target,fixed=fixed,tracked=tracked_score,tracked_power=tracked,
                                fundamental=f1,time=np.arange(len(p))*.5+.25,low=low,
                                initial_psd=p[:2].mean(0))
        with np.load(target) as z:
            low=z['low'];tr=z['tracked']
        for ch in range(12):
            rows.append(dict(file=r.file,detector=r.detector,medium=r.medium,kv=r.kv,ch=ch+1,
                             ordinary=str(ch+1) in str(r.channels).split(';'),
                             mean_excursion_uv=low[ch,0],rms_excursion_db=low[ch,1],
                             fundamental_span_hz=low[ch,2],mean_step_uv=low[ch,3],
                             native_amplitude_excursion_db=np.max(tr[ch])))
        print('FEATURE',r.file,flush=True)
    pd.DataFrame(rows).to_csv(OUT/'channel_features.csv',index=False,encoding='utf-8-sig')


def run():
    features()
    inv=pd.read_csv(OUT/'records.csv')
    inv['split']=''
    for _,g in inv.groupby('group'):
        order=g.sort_values('file').index
        n=len(order)
        inv.loc[order[:(n+1)//2],'split']='discovery'
        inv.loc[order[(n+1)//2:],'split']='validation'
    inv.to_csv(OUT/'split_manifest.csv',index=False,encoding='utf-8-sig')
    arrays={}
    for r in inv.itertuples():
        with np.load(OUT/'cache'/(r.file+'.features.npz')) as z:
            arrays[r.file]={k:z[k] for k in ('fixed','tracked','initial_psd','low')}
    candidates=[];assess=[];audit=[]
    for detector in ('TC1','TC2'):
        ctrl=inv[(inv.detector==detector)&(inv.medium=='control')]
        ctrain=ctrl[ctrl.split=='discovery']
        ctest=ctrl[ctrl.split=='validation']
        for medium in ('fresh','salt'):
            low=inv[(inv.detector==detector)&(inv.medium==medium)&(inv.kv.isin([5,10]))]
            train=low[low.split=='discovery'];test=low[low.split=='validation']
            good=set(range(1,13))
            for r in pd.concat([train,ctrain]).itertuples():good&={int(c) for c in r.channels.split(';')}
            for family in ('fixed','tracked'):
                bg=np.stack([arrays[f][family] for f in ctrain.file])
                data=np.stack([arrays[f][family] for f in train.file])
                threshold=bg.max(0)
                score=np.median(data,axis=0)/np.maximum(threshold,.02)
                for ch in range(12):
                    if ch+1 not in good:score[ch]=0
                if family=='fixed':
                    score[:,:4]=0;score[:,19901:]=0
                selected=[]
                for _ in range(5):
                    ch,k=np.unravel_index(score.argmax(),score.shape)
                    selected.append((ch,k,float(score[ch,k])))
                    if family=='fixed':score[ch,max(0,k-30):k+31]=0
                    else:score[ch,k]=0
                for rank,(ch,k,sc) in enumerate(selected,1):
                    desc=f'{k*10} Hz' if family=='fixed' else f'H{k+1}'
                    key=dict(detector=detector,medium=medium,family=family,rank=rank,ch=ch+1,index=k,feature=desc)
                    candidates.append(dict(**key,discovery_ratio=sc,threshold_db=threshold[ch,k]))
                    for role,records in [('target_discovery',train),('target_validation',test),('control_validation',ctest)]:
                        values=[]
                        for r in records.itertuples():
                            if ch+1 not in {int(c) for c in r.channels.split(';')}:continue
                            value=arrays[r.file][family][ch,k];values.append(value)
                            assess.append(dict(**key,role=role,file=r.file,kv=r.kv,value_db=value,
                                               threshold_db=threshold[ch,k],exceeds=bool(value>threshold[ch,k])))
                    if family=='fixed' and rank==1:
                        for r in low.itertuples():
                            with np.load(r.cache) as z: p=z['psd'][:,ch]
                            rf,rp=follow_ridge(p,k)
                            ridge=excursion(10*np.log10(np.maximum(rp[:,None],1e-30)))[0]
                            audit.append(dict(**key,file=r.file,split=r.split,fixed_excursion_db=arrays[r.file]['fixed'][ch,k],
                                              ridge_excursion_db=ridge,ridge_span_hz=np.ptp(rf[:24])))
    pd.DataFrame(candidates).to_csv(OUT/'candidates.csv',index=False,encoding='utf-8-sig')
    table=pd.DataFrame(assess)
    table.to_csv(OUT/'candidate_evaluation.csv',index=False,encoding='utf-8-sig')
    summary=table.groupby(['detector','medium','family','rank','ch','feature','role']).agg(
        records=('exceeds','size'),exceeds=('exceeds','sum'),median_db=('value_db','median')).reset_index()
    summary.to_csv(OUT/'candidate_summary.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(audit).to_csv(OUT/'ridge_audit.csv',index=False,encoding='utf-8-sig')
    print(summary[summary['rank']==1].to_string(index=False),flush=True)


if __name__=='__main__':run()
