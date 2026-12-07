"""Timed plateau, multiband and array-envelope study with uncertain operator timing."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import ndimage
from tank_narrowband_extract import OUT as PRE

OUT=PRE.parent/'tank_timed_20261125'
F=np.arange(2001)*100


def state_effect(t,x,shift=0):
    before=(t>=1)&(t<3)
    middle=(t>=6+shift)&(t<10+shift)
    after=t>=t[-1]-1
    a,b,c=[np.median(x[m],axis=0) for m in (before,middle,after)]
    d1=b-a;d2=b-c
    return np.where(d1*d2>0,np.sign(d1)*np.minimum(abs(d1),abs(d2)),0)


def run():
    (OUT/'cache').mkdir(parents=True,exist_ok=True)
    inv=pd.read_csv(PRE/'split_manifest.csv')
    features={};small=[]
    for r in inv.itertuples():
        target=OUT/'cache'/(r.file+'.npz')
        if not target.exists():
            with np.load(r.cache) as z:p=z['psd'];m=z['mean'];v=z['variance']
            t=np.arange(len(p))*.5+.25
            bands=np.stack([ndimage.uniform_filter1d(p,n,axis=-1,mode='nearest')[:,:,::10]*(n*10) for n in (31,101)],axis=-1)
            db=10*np.log10(np.maximum(bands,1e-30))
            effects=np.stack([state_effect(t,db,s) for s in (-1,0,1)])
            with np.load(PRE/'cache'/(r.file+'.features.npz')) as z:core=z['tracked_power'];f1=z['fundamental']
            relative=[]
            for h in range(1,11):
                centers=abs((h*f1+200000)%400000-200000)/10
                idx=np.clip(np.rint(centers).astype(int)[:,:,None]+np.r_[np.arange(-20,-4),np.arange(5,21)],0,20000)
                side=p[np.arange(len(p))[:,None,None],np.arange(12)[None,:,None],idx].sum(-1)*10
                relative.append(10*np.log10(np.maximum(side,1e-30)/np.maximum(core[:,:,h-1],1e-30)))
            shoulder=np.stack(relative,axis=-1)
            np.savez_compressed(target,power=bands,effects=effects,t=t,core=core,f1=f1,shoulder=shoulder,
                                mean=m,variance=v,shoulder_effect=state_effect(t,shoulder))
        with np.load(target) as z:
            features[r.file]=z['effects'][1]
            t=z['t'];f1=z['f1'];core=z['core'];sh=z['shoulder']
            for ch in range(12):
                small.append(dict(file=r.file,detector=r.detector,medium=r.medium,kv=r.kv,ch=ch+1,
                                  f1_effect_hz=state_effect(t,f1)[ch],
                                  largest_core_effect_db=np.max(abs(state_effect(t,10*np.log10(core[:,ch])))),
                                  largest_shoulder_effect_db=np.max(abs(state_effect(t,sh[:,ch])))))
    pd.DataFrame(small).to_csv(OUT/'comb_effects.csv',index=False,encoding='utf-8-sig')
    rows=[];chosen=[]
    for det in ('TC1','TC2'):
        control=inv[(inv.detector==det)&(inv.medium=='control')]
        ct=control[control.split=='discovery'];cv=control[control.split=='validation']
        null=np.stack([features[f] for f in ct.file])
        threshold=np.maximum(np.max(abs(null),axis=0),.1)
        for med in ('fresh','salt'):
            low=inv[(inv.detector==det)&(inv.medium==med)&inv.kv.isin([5,10])]
            train=low[low.split=='discovery'];valid=low[low.split=='validation']
            effects=np.stack([features[f] for f in train.file]);middle=np.median(effects,axis=0)
            score=abs(middle)/threshold*np.mean(np.sign(effects)==np.sign(middle),axis=0)**2
            good=set(range(1,13))
            for r in train.itertuples():good&={int(c) for c in r.channels.split(';')}
            for ch in range(12):
                if ch+1 not in good:score[ch]=0
            score[:,:5]=0;score[:,1990:]=0
            for rank in range(1,9):
                ch,k,w=np.unravel_index(score.argmax(),score.shape)
                direction=np.sign(middle[ch,k,w])
                key=dict(detector=det,medium=med,rank=rank,ch=ch+1,center_hz=F[k],bins=[31,101][w],index=k,width_index=w,
                         direction=direction,threshold_db=threshold[ch,k,w],discovery_score=score[ch,k,w])
                chosen.append(key)
                for role,records in [('discovery',train),('validation',valid),('control_validation',cv)]:
                    for r in records.itertuples():
                        with np.load(OUT/'cache'/(r.file+'.npz')) as z:eff=z['effects'][:,ch,k,w]
                        rows.append(dict(**key,file=r.file,kv=r.kv,role=role,effect_db=eff[1],
                                         exceeds=bool(direction*eff[1]>threshold[ch,k,w]),
                                         all_shifts_exceed=bool(np.all(direction*eff>threshold[ch,k,w]))))
                score[ch,max(0,k-10):k+11,:]=0
    pd.DataFrame(chosen).to_csv(OUT/'candidates.csv',index=False,encoding='utf-8-sig')
    d=pd.DataFrame(rows);d.to_csv(OUT/'evaluation.csv',index=False,encoding='utf-8-sig')
    summary=d.groupby(['detector','medium','rank','ch','center_hz','bins','role','kv']).agg(n=('file','size'),hits=('exceeds','sum'),robust=('all_shifts_exceed','sum'),median_db=('effect_db','median')).reset_index()
    summary.to_csv(OUT/'summary.csv',index=False,encoding='utf-8-sig')
    print(summary[summary['rank']<=2].to_string(index=False))


if __name__=='__main__':run()
