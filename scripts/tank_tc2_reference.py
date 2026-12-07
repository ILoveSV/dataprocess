"""CH8-timed TC2 low-voltage screen; CH8 is an electrical proxy, not physical truth."""
import numpy as np
import pandas as pd
from scipy import ndimage,signal
from tank_narrowband_extract import OUT


def coefficient(p,on,off):
    t=np.arange(len(p))*.5+.25
    use=(t>=1)&(t<min(15,t[-1]))&(abs(t-on)>.5)&(abs(t-off)>.5)
    t=t[use];q=((t>=on)&(t<off)).astype(float)
    a=np.column_stack([np.ones(len(t)),t-t.mean()])
    q-=a@np.linalg.lstsq(a,q,rcond=None)[0]
    if q@q<.1:return np.full(p.shape[1:],np.nan)
    return np.einsum('t,tcf->cf',q,p[use])/(q@q)


def main():
    inv=pd.read_csv(OUT/'split_manifest.csv')
    low=inv[(inv.detector=='TC2')&(inv.medium=='salt')&inv.kv.isin([5,10])]
    refs=[];beta={}
    for r in low.itertuples():
        with np.load(r.cache) as z:m=z['mean'][:,7];p=z['psd']
        d=np.diff(ndimage.median_filter(m,3))
        a=10+np.argmin(d[10:80]);b=a+30+np.argmax(d[a+30:])
        on=(a+1)*.1;off=(b+1)*.1
        refs.append(dict(file=r.file,kv=r.kv,split=r.split,on_s=on,off_s=off,
                         down_v=d[a],up_v=d[b]))
        x=10*np.log10(np.maximum(ndimage.uniform_filter1d(p,7,axis=-1,mode='nearest')*70,1e-30))
        beta[r.file]=coefficient(x,on,off)
    pd.DataFrame(refs).to_csv(OUT/'TC2_CH8_reference_times.csv',index=False,encoding='utf-8-sig')
    control=inv[(inv.detector=='TC2')&(inv.medium=='control')]
    null={}
    for r in control.itertuples():
        with np.load(r.cache) as z:p=z['psd']
        x=10*np.log10(np.maximum(ndimage.uniform_filter1d(p,7,axis=-1,mode='nearest')*70,1e-30))
        effects=np.stack([coefficient(x,s['on_s'],s['off_s']) for s in refs if s['split']=='discovery'])
        null[r.file]=np.nanmax(abs(effects),axis=0)
    train=low[low.split=='discovery'];test=low[low.split=='validation']
    ctrain=control[control.split=='discovery'];ctest=control[control.split=='validation']
    b=np.stack([beta[f] for f in train.file]);med=np.median(b,axis=0)
    threshold=np.max([null[f] for f in ctrain.file],axis=0)
    score=abs(med)/np.maximum(threshold,.05)*np.mean(np.sign(b)==np.sign(med),axis=0)**4
    score[:,:4]=0;score[:,19901:]=0
    good=set(range(1,13))
    for r in train.itertuples():good&={int(v) for v in r.channels.split(';')}
    for ch in range(12):
        if ch+1 not in good:score[ch]=0
    rows=[]
    for rank in range(1,11):
        ch,k=np.unravel_index(score.argmax(),score.shape)
        for role,records,values in [('discovery',train,beta),('validation',test,beta),('control_validation',ctest,null)]:
            for r in records.itertuples():
                value=values[r.file][ch,k]
                hit=value*np.sign(med[ch,k])>threshold[ch,k] if role!='control_validation' else value>threshold[ch,k]
                rows.append(dict(rank=rank,ch=ch+1,frequency_hz=k*10,role=role,file=r.file,
                                 effect_db=value,threshold_db=threshold[ch,k],exceeds=hit,discovery_score=score[ch,k]))
        score[ch,max(0,k-30):k+31]=0
    d=pd.DataFrame(rows);d.to_csv(OUT/'TC2_CH8_referenced_candidates.csv',index=False,encoding='utf-8-sig')
    summary=d.groupby(['rank','ch','frequency_hz','role']).agg(n=('exceeds','size'),hits=('exceeds','sum'),median_db=('effect_db','median')).reset_index()
    summary.to_csv(OUT/'TC2_CH8_referenced_summary.csv',index=False,encoding='utf-8-sig')
    print(summary.head(15).to_string(index=False))


if __name__=='__main__':main()
