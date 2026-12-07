"""Frozen discovery-band envelope fusion, nominal-time replay and plots."""
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from tank_timed_search import OUT,PRE


def run():
    inv=pd.read_csv(PRE/'split_manifest.csv');cand=pd.read_csv(OUT/'candidates.csv')
    rows=[];stats=[];correlations=[];levels=[]
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,'font.size':9})
    fig,axes=plt.subplots(2,2,figsize=(14,8),layout='constrained')
    for ax,(det,med) in zip(axes.flat,[(d,m) for d in ('TC1','TC2') for m in ('fresh','salt')]):
        c=cand[(cand.detector==det)&(cand.medium==med)].drop_duplicates('ch').head(4)
        dataset=inv[(inv.detector==det)&((inv.medium=='control')|((inv.medium==med)&inv.kv.isin([5,10])))]
        records=[]
        for r in dataset.itertuples():
            with np.load(OUT/'cache'/(r.file+'.npz')) as z:
                t=z['t'];power=z['power'][:,c.ch.to_numpy()-1,c['index'].to_numpy(),c.width_index.to_numpy()]
            x=10*np.log10(np.maximum(power,1e-30));base=np.median(x[(t>=1)&(t<3)],axis=0);x-=base
            y=np.full(len(t),-1)
            if r.medium=='control':y[t>=1]=0
            else:
                y[(t>=1)&(t<3)]=0;y[(t>=6)&(t<10)]=1
                y[t>=max(14,t[-1]-1)]=0
            records.append((r,t,x,y))
            if r.medium!='control':
                for j,feature in enumerate(c.itertuples()):
                    levels.append(dict(file=r.file,detector=det,medium=med,kv=r.kv,split=r.split,ch=feature.ch,
                                       center_hz=feature.center_hz,bins=feature.bins,
                                       before_uv=np.sqrt(np.median(power[(t>=1)&(t<3),j]))*1e6,
                                       middle_uv=np.sqrt(np.median(power[(t>=6)&(t<10),j]))*1e6,
                                       final_uv=np.sqrt(np.median(power[t>=t[-1]-1,j]))*1e6))
            corr=np.corrcoef(x.T)
            correlations.append(dict(file=r.file,detector=det,medium=r.medium,kv=r.kv,split=r.split,
                                     median_envelope_corr=np.median(corr[np.triu_indices(len(c),1)])))
        training=[v for v in records if v[0].split=='discovery']
        X=np.concatenate([x[y>=0] for r,t,x,y in training]);Y=np.concatenate([y[y>=0] for r,t,x,y in training])
        weights=np.concatenate([np.full(np.sum(y>=0),1/np.sum(y>=0)) for r,t,x,y in training]);weights*=len(weights)/len(training)
        pipe=make_pipeline(StandardScaler(),LogisticRegression(C=.1,class_weight='balanced'))
        pipe.fit(X,Y,logisticregression__sample_weight=weights)
        (OUT/f'model_{det}_{med}.json').write_text(json.dumps(dict(features=c.to_dict('records'),
            scale=pipe[0].scale_.tolist(),mean=pipe[0].mean_.tolist(),coefficients=pipe[1].coef_.tolist(),intercept=pipe[1].intercept_.tolist()),indent=2),encoding='utf8')
        for r,t,x,y in records:
            prob=pipe.predict_proba(x)[:,1]
            for state in (0,1):
                use=(y==state)&(t>=3)
                if use.any():stats.append(dict(detector=det,medium=med,file=r.file,kind=r.medium,kv=r.kv,split=r.split,
                                               nominal_state=state,n=int(use.sum()),correct=int(np.sum((prob[use]>=.5)==state))))
            rows.extend(dict(detector=det,medium=med,file=r.file,kind=r.medium,kv=r.kv,split=r.split,time_s=tt,nominal_state=yy,score=ss) for tt,yy,ss in zip(t,y,prob))
            if r.split=='validation':
                ax.plot(t,prob,color='#aaaaaa' if r.medium=='control' else '#176b90' if r.kv==5 else '#bd6a30',
                        alpha=.22 if r.medium=='control' else .85,lw=.6 if r.medium=='control' else 1.2)
        ax.axvspan(6,10,color='#1b8e75',alpha=.08);ax.axvline(5,color='.4',ls=':');ax.axvline(12,color='.4',ls=':')
        ax.axhline(.5,color='.4',ls='--',lw=.7);ax.set(title=f'{det} / {med} / {len(c)}路频带融合',ylabel='名义加压得分',xlabel='采集时间(s)',ylim=(-.03,1.03));ax.grid(alpha=.2)
    fig.suptitle('内部留出回放｜蓝5 kV、橙10 kV、灰背景｜5/12 s为约略时刻，不是同步真值')
    fig.savefig(OUT/'01_array_replay.png',dpi=145);plt.close(fig)
    pd.DataFrame(rows).to_csv(OUT/'array_timeline.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(stats).to_csv(OUT/'array_scores.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(correlations).to_csv(OUT/'envelope_correlations.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(levels).to_csv(OUT/'band_levels.csv',index=False,encoding='utf-8-sig')
    result=pd.DataFrame(stats).query('split=="validation"').groupby(['detector','medium','kind','kv','nominal_state'])[['n','correct']].sum()
    result.to_csv(OUT/'array_validation_summary.csv',encoding='utf-8-sig');print(result.to_string())
    fig,axes=plt.subplots(2,2,figsize=(14,8),layout='constrained')
    for ax,(det,med) in zip(axes.flat,[(d,m) for d in ('TC1','TC2') for m in ('fresh','salt')]):
        c=cand[(cand.detector==det)&(cand.medium==med)&(cand['rank']==1)].iloc[0]
        data=inv[(inv.detector==det)&(inv.medium==med)&inv.kv.isin([5,10])]
        for r in data.itertuples():
            with np.load(OUT/'cache'/(r.file+'.npz')) as z:
                t=z['t'];p=z['power'][:,int(c.ch)-1,int(c['index']),int(c.width_index)]
            ax.plot(t,np.sqrt(p)*1e6,color='#176b90' if r.kv==5 else '#bd6a30',ls='-' if r.split=='validation' else '--',alpha=.65,lw=1)
        ax.axvline(5,color='.4',ls=':');ax.axvline(12,color='.4',ls=':');ax.grid(alpha=.2)
        ax.set(title=f'{det}/{med} CH{int(c.ch)} {c.center_hz/1000:.1f}kHz，{int(c.bins)*10}Hz积分',ylabel='带内RMS (µV)',xlabel='时间(s)')
    fig.suptitle('第一候选全记录幅值｜蓝5 kV、橙10 kV，实线留出，未按信号峰值对齐')
    fig.savefig(OUT/'02_band_profiles.png',dpi=145);plt.close(fig)


if __name__=='__main__':run()
