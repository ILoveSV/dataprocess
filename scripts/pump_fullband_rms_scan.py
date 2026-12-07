"""Exhaustive native-grid band RMS contrasts, then frozen historical replay."""
import json

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from pump_ordinary_band_rms import CH, ROOT, WIDTHS, fit_model, integrated, labels, state_rows

OUT=ROOT/'analysis/pump_fullband_rms_20261126'
MAX_HZ=200_000


def read_groups(date):
    for path in sorted((ROOT/'experiments'/f'{date}_pump'/'cache').iterdir()):
        if not path.is_dir() or (date=='20261111' and path.name=='back'):continue
        m=json.loads((path/'metadata.json').read_text(encoding='utf-8'))
        h=m['health']; good=np.array([not (h[c-1]['automatic_bad'] or h[c-1]['automatic_suspect']) for c in CH])
        assert all(h[c-1]['channel_index']==c for c in CH)
        with np.load(path/'features.npz') as z:
            ix=np.flatnonzero(z['epoch_counts']==5)
            raw=z['epoch_psd']
        assert raw.shape[2]==MAX_HZ+1
        starts=ix*5; cal=(starts>=5)&(starts<15)
        assert cal.sum()==2
        y,_=labels(path.name,date,starts,m['duration_s'],guard=2 if date=='20261111' else 0)
        y[starts<15]='CAL'
        sums=[np.cumsum(np.pad(raw[ix,c-1],((0,0),(1,0))),axis=-1,dtype='float64') if good[j] else None
              for j,c in enumerate(CH)]
        del raw
        yield dict(case=path.name,date=date,good=good,starts=starts,y=y,cal=cal),sums


def band_db(sums,centers,width,cal):
    power=integrated(sums,centers,width)
    return 10*np.log10(power/np.median(power[cal],axis=0))


def full_stats():
    # Keep per-file contrasts, not a dense candidate-by-window array across all widths.
    stats={w:{c:[] for c in CH} for w in WIDTHS}
    for r,sums in read_groups('20261111'):
        on=np.char.startswith(r['y'],'RUN');off=r['y']=='STOP'
        assert on.any() and off.any()
        for j,ps in enumerate(sums):
            if ps is None:continue
            for w in WIDTHS:
                f=np.arange(1+w//2,MAX_HZ-w//2+1)
                x=band_db(ps,f,w,r['cal']);a=x[on];b=x[off]
                m1=np.median(a,axis=0);m0=np.median(b,axis=0)
                sd=np.sqrt((a.var(axis=0)+b.var(axis=0))/2)
                stats[w][CH[j]].append(np.array([m1-m0,sd,(m1+m0)/2],dtype='float32'))
        print('training full grid',r['case'],flush=True)
    return stats


def ranks(stats,w):
    f=np.arange(1+w//2,MAX_HZ-w//2+1)
    matrices={}
    for ch,blocks in stats[w].items():
        if len(blocks)<5:continue
        a=np.array(blocks);d,noise,threshold=np.median(a,axis=0)
        direction=(np.sign(a[:,0])==np.sign(d)).mean(axis=0)
        score=abs(d)/np.maximum(noise,.5)*direction**4
        matrices[ch]=d,score,direction,threshold,len(blocks)
    candidates=[]
    for mode in ('signed','enhance'):
        work={ch:np.where(m[0]>0,m[1],0) if mode=='enhance' else m[1].copy() for ch,m in matrices.items()}
        n={ch:0 for ch in work}
        for i in range(12):
            ch=max(work,key=lambda c:work[c].max());idx=int(work[ch].argmax());value=work[ch][idx]
            if value<=0:break
            d,_,direct,threshold,nfiles=matrices[ch]
            candidates.append(dict(mode=mode,rank=i+1,ch=ch,hz=int(f[idx]),width=w,score=value,
                training_db=d[idx],train_direction_fraction=direct[idx],train_eligible_files=nfiles,threshold_db=threshold[idx]))
            lo=max(0,idx-max(150,w//2));hi=idx+max(150,w//2)+1
            work[ch][lo:hi]=0;n[ch]+=1
            if n[ch]>=2:work[ch][:]=0
    return candidates,pd.DataFrame([dict(width=w,ch=c,first_center_hz=f[0],last_center_hz=f[-1],
                                       centers=len(f),train_files=m[-1]) for c,m in matrices.items()])


def evaluate(candidates):
    unique=candidates[['ch','hz','width']].drop_duplicates().reset_index(drop=True)
    unique['k']=unique.index
    c=candidates.merge(unique,on=['ch','hz','width'])
    c['j']=c.ch.map({j:i for i,j in enumerate(CH)})
    group=[]
    for date in ('20261111','20261112'):
        for r,sums in read_groups(date):
            x=np.zeros((1,len(r['starts']),len(CH),len(unique)),dtype='float32')
            for v in unique.itertuples():
                j=list(CH).index(v.ch)
                if sums[j] is not None:x[0,:,j,v.k]=band_db(sums[j],v.hz,v.width,r['cal'])
            group.append(dict(r,x=x))
    train=[r for r in group if r['date']=='20261111'];test=[r for r in group if r['date']=='20261112']
    series=[]; detail=[]
    for (w,mode),a in c.groupby(['width','mode']):
        a=a.sort_values('rank')
        series.extend(fit_model(train,test,a.head(6),0,f'{w}Hz_{mode}'))
        detail.extend(dict(row,mode=mode) for row in state_rows(test,a,0))
    p=pd.DataFrame(series);m=p[p.label!='UNKNOWN'].copy()
    m['state']=np.where(m.label.str.startswith('RUN'),'RUN','STOP')
    m['correct']=m.score.notna()&((m.score>=.5)==m.state.eq('RUN'))
    summary=m.groupby(['model','state']).correct.agg(['sum','size'])
    summary.to_csv(OUT/'pump_summary.csv',encoding='utf-8-sig')
    m.groupby(['model','case','state']).correct.agg(['sum','size']).to_csv(OUT/'pump_by_file.csv',encoding='utf-8-sig')
    p.to_csv(OUT/'pump_replay.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(detail).to_csv(OUT/'pump_test_single_bands.csv',index=False,encoding='utf-8-sig')
    print(summary.to_string())


def battery_platform_scan():
    cache=ROOT/'analysis/battery_20261120/reference_search/spectral_cache'
    data=[]
    for p in sorted(cache.glob('*.npz')):
        with np.load(p) as z:
            if np.all(z['counts'][2:]>0):
                assert np.array_equal(z['f'],np.arange(20001)*10)
                data.append(z['psd'][2:4,CH-1,:])
    psd=np.array(data)
    s=np.cumsum(np.pad(psd,((0,0),(0,0),(0,0),(1,0))),axis=-1)
    k=np.arange(4,19998)  # frequency bins 1 through 20000; use all complete positive bands
    q=integrated(s,k,7)*10
    effects=10*np.log10(q[:,0]/q[:,1]);med=np.median(effects,axis=0)
    consistent=(np.sign(effects)==np.sign(med)).sum(axis=0)
    rms=np.median(np.sqrt(q)*1e6,axis=0)
    rows=[]; details=[]
    for j,ch in enumerate(CH):
        score=abs(med[j])*(consistent[j]/len(q))**4
        for _ in range(5):
            i=score.argmax();rows.append(dict(ch=ch,hz=k[i]*10,delta_db=med[j,i],same_direction=consistent[j,i],
                  n_files=len(q),down_rms_uv=rms[0,j,i],up_rms_uv=rms[1,j,i]));score[abs(k-k[i])<=15]=0
        i=int(np.flatnonzero(k*10==42230)[0]);details.append(dict(ch=ch,hz=42230,delta_db=med[j,i],
             same_direction=consistent[j,i],n_files=len(q),down_rms_uv=rms[0,j,i],up_rms_uv=rms[1,j,i]))
    pd.DataFrame(rows).to_csv(OUT/'battery_platform_candidates.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(details).to_csv(OUT/'battery_42k_check.csv',index=False,encoding='utf-8-sig')
    print('Battery files/centers:',len(q),len(k))
    print(pd.DataFrame(rows).sort_values('delta_db',key=abs,ascending=False).head(12).to_string(index=False))


def plot():
    data=pd.read_csv(OUT/'pump_summary.csv')
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,ax=plt.subplots(1,2,figsize=(10,4),sharey=True,layout='constrained')
    for a,mode in zip(ax,['signed','enhance']):
        for i,w in enumerate(WIDTHS):
            sub=data[data.model==f'{w}Hz_{mode}'].set_index('state')
            for j,(state,color) in enumerate([('RUN','#b86942'),('STOP','#28778b')]):
                q=sub.loc[state]; x=i+(j-.5)*.35; y=q['sum']/q['size']
                a.bar(x,y,width=.31,color=color,label=state if i==0 else None)
                a.text(x,y+.018,f"{q['sum']}/{q['size']}",ha='center',fontsize=9)
        a.set(xticks=range(4),xticklabels=WIDTHS,xlabel='积分带宽 (Hz)',ylim=(0,1.14),
              title='允许增强或减弱' if mode=='signed' else '只选择训练期增强带');a.legend();a.grid(axis='y',alpha=.18)
    ax[0].set_ylabel('次日稳定窗判对比例')
    fig.suptitle('水泵全频窄带 RMS：逐 1 Hz 扫描后冻结频带｜不使用 CH8、CH11')
    fig.savefig(OUT/'pump_full_scan.png',dpi=150);plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    stats=full_stats();rows=[];cov=[]
    for w in WIDTHS:
        selected,coverage=ranks(stats,w);rows.extend(selected);cov.append(coverage)
    del stats
    cand=pd.DataFrame(rows)
    cand.to_csv(OUT/'pump_training_candidates.csv',index=False,encoding='utf-8-sig')
    pd.concat(cov).to_csv(OUT/'pump_scan_coverage.csv',index=False,encoding='utf-8-sig')
    evaluate(cand);battery_platform_scan();plot()


if __name__=='__main__':main()
