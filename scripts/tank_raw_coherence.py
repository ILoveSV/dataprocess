"""Equal-length raw waveform coherence, separate from envelope correlations."""
import json
import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft
from tank_timed_search import OUT,PRE

BANDS=[(48000,52000),(101900,102700),(197900,198800)]


def run():
    inv=pd.read_csv(PRE/'split_manifest.csv')
    chosen=inv[(inv.medium=='salt')&inv.kv.isin([5,10])]
    control=pd.concat([g.sort_values('file').iloc[np.r_[0:2,len(g)-2:len(g)]] for _,g in inv[inv.medium=='control'].groupby('detector')])
    chosen=pd.concat([chosen,control]).drop_duplicates('file')
    rows=[]
    for r in chosen.itertuples():
        target=OUT/'cache'/(r.file+'.coherence.npz')
        if not target.exists():
            cachemeta=json.loads((PRE/'cache'/r.file.replace('.tdms','.json')).read_text('utf8'))
            assert all(q['integrity_ok'] and q['time_compatible'] for q in cachemeta['qc'])
            f=np.arange(20001)*10;ix=np.flatnonzero(np.logical_or.reduce([(f>=a)&(f<=b) for a,b in BANDS]))
            parts=[];carry=np.empty((12,0));seen=0;w=np.hanning(40001)[:-1]
            with TdmsFile.open(r.source) as td:
                g,=td.groups();refs=g.channels()
                for block in td.data_chunks():
                    cc=block[g.name].channels()
                    if not len(cc[0]):continue
                    assert len(cc)==12 and all(c.offset==seen and c.name==ref.name for c,ref in zip(cc,refs))
                    x=np.stack([c[:] for c in cc]);seen+=x.shape[1]
                    x=np.concatenate([carry,x],axis=1);n=x.shape[1]//40000;carry=x[:,n*40000:].copy()
                    if n:
                        a=x[:,:n*40000].reshape(12,n,40000)
                        z=fft.rfft((a-a.mean(-1,keepdims=True))*w,axis=-1)
                        parts.append(z[:,:,ix].transpose(1,0,2).astype('complex64'))
                assert seen==len(refs[0])
            z=np.concatenate(parts);t=np.arange(len(z))*.1+.05
            matrices=[]
            masks=[(t>=1)&(t<3),(t>=6)&(t<8),np.arange(len(t))>=len(t)-20]
            for mask in masks:
                a=z[mask];cross=np.einsum('tcf,tdf->cdf',a,a.conj())/len(a)
                p=np.mean(abs(a)**2,axis=0)
                coh=abs(cross)**2/np.maximum(p[:,None,:]*p[None,:,:],1e-30)
                matrices.append(np.stack([np.mean(coh[:,:,(f[ix]>=lo)&(f[ix]<=hi)],axis=-1) for lo,hi in BANDS]))
            np.savez_compressed(target,coherence=matrices,selected_frequency_hz=f[ix])
            print('RAW',r.file,flush=True)
        with np.load(target) as z:mat=z['coherence']
        good=[int(v)-1 for v in r.channels.split(';')]
        for band,(lo,hi) in enumerate(BANDS):
            for ch in good:
                for other in good:
                    if other<=ch:continue
                    a,b,c=mat[:,band,ch,other]
                    rows.append(dict(file=r.file,detector=r.detector,medium=r.medium,kv=r.kv,ch1=ch+1,ch2=other+1,
                                     lo_hz=lo,hi_hz=hi,before=a,middle=b,after=c,change=b-a))
    pd.DataFrame(rows).to_csv(OUT/'raw_coherence_pairs.csv',index=False,encoding='utf-8-sig')


if __name__=='__main__':run()
