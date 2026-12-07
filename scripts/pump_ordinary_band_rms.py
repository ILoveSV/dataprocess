"""Battery-style band RMS transfer to pump channels other than CH8/CH11."""
import json

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from narrowband_transfer_pump import ROOT, labels

OUT=ROOT/'analysis/pump_ordinary_band_rms_20261126'
CH=np.array([1,2,3,4,5,6,7,9,10,12])
F=np.arange(2000,198001,10)
WIDTHS=[71,311,1011,3001]


def integrated(p,center,width):
    half=width//2
    return np.maximum(p[...,center+half+1]-p[...,center-half],1e-30)


def records():
    for date in ('20261111','20261112'):
        folders=ROOT/'experiments'/f'{date}_pump'/'cache'
        for folder in sorted(folders.iterdir()):
            if not folder.is_dir() or (date=='20261111' and folder.name=='back'):
                continue
            m=json.loads((folder/'metadata.json').read_text(encoding='utf-8'))
            h=m['health']
            good=np.array([not (h[i-1]['automatic_bad'] or h[i-1]['automatic_suspect']) for i in CH])
            assert all(h[i-1]['channel_index']==i for i in CH)
            with np.load(folder/'features.npz') as z:
                keep=z['epoch_counts']==5
                full=z['epoch_psd']
            starts=np.flatnonzero(keep)*5
            p=np.empty((len(WIDTHS),len(starts),len(CH),len(F)),dtype='float32')
            for j,ch in enumerate(CH):
                # Keep original 1 Hz bin integration; sparsify only the centers searched.
                sums=np.cumsum(np.pad(full[keep,ch-1,:],((0,0),(1,0))),axis=-1,dtype='float64')
                for k,width in enumerate(WIDTHS):p[k,:,j]=integrated(sums,F,width)
            cal=(starts>=5)&(starts<15)
            assert cal.sum()==2
            ref=np.median(p[:,cal],axis=1,keepdims=True)
            x=10*np.log10(p/ref)
            y0,_=labels(folder.name,date,starts,m['duration_s'],guard=0)
            y2,_=labels(folder.name,date,starts,m['duration_s'],guard=2)
            y=y2 if date=='20261111' else y0
            y[starts<15]='CAL'
            del full
            print(date,folder.name,'ready',flush=True)
            yield dict(date=date,case=folder.name,x=x,starts=starts,cal=cal,
                       battery_uv=np.sqrt(p[0,:,:,np.searchsorted(F,42230)])*1e6,y=y,good=good)


def select(train,w):
    effects=[];within=[];mids=[]
    for r in train:
        x=r['x'][w].copy(); x[:,~r['good']]=np.nan
        a=x[np.char.startswith(r['y'],'RUN')];b=x[r['y']=='STOP']
        effects.append(np.median(a,axis=0)-np.median(b,axis=0))
        mids.append((np.median(a,axis=0)+np.median(b,axis=0))/2)
        within.append(np.sqrt((np.var(a,axis=0)+np.var(b,axis=0))/2))
    effects=np.array(effects)
    avail=np.isfinite(effects).sum(0)
    usable=avail[:,0]>=5
    effect=np.zeros_like(effects[0]);floor=effect.copy();direction=effect.copy();threshold=effect.copy()
    effect[usable]=np.nanmedian(effects[:,usable],axis=0)
    floor[usable]=np.maximum(np.nanmedian(np.asarray(within)[:,usable],axis=0),.5)
    direction[usable]=np.sum(np.sign(effects[:,usable])==np.sign(effect[usable]),axis=0)/avail[usable]
    threshold[usable]=np.nanmedian(np.asarray(mids)[:,usable],axis=0)
    score=np.divide(abs(effect),floor,out=np.zeros_like(effect),where=floor>0)*direction**4
    rows=[]
    rank=score.copy();max_per_ch=np.zeros(len(CH),int)
    for i in range(12):
        j,k=np.unravel_index(np.argmax(rank),rank.shape)
        if rank[j,k]<=0:break
        rows.append(dict(j=j,k=k,ch=CH[j],hz=F[k],width=WIDTHS[w],score=score[j,k],
                         training_db=effect[j,k],train_direction_fraction=direction[j,k],
                         train_eligible_files=avail[j,k],threshold_db=threshold[j,k]))
        rank[j,abs(F-F[k])<=max(150,WIDTHS[w]//2)]=0
        max_per_ch[j]+=1
        if max_per_ch[j]>=2:rank[j]=0
    return pd.DataFrame(rows)


def state_rows(test,features,w):
    for r in test:
        for f in features.itertuples():
            if not r['good'][f.j]:continue
            x=r['x'][w,:,f.j,f.k]
            for kind in ('RUN','STOP'):
                mask=np.char.startswith(r['y'],kind)
                if mask.any():
                    pred=(x[mask]-f.threshold_db)*np.sign(f.training_db)>0
                    yield dict(case=r['case'],ch=f.ch,hz=f.hz,width=f.width,state=kind,
                          median_db=np.median(x[mask]),n=mask.sum(),correct=(pred==(kind=='RUN')).sum())


def fit_model(train,test,features,w,name):
    pairs=list(zip(features.j,features.k))
    def feature(r):
        q=np.column_stack([r['x'][w,:,j,k] for j,k in pairs]);ok=np.array([r['good'][j] for j,k in pairs])
        q[:,~ok]=0
        return q,ok.sum()
    X=[];Y=[];W=[]
    for r in train:
        a,available=feature(r)
        mask=~np.isin(r['y'],['CAL','UNKNOWN'])
        if available and mask.any():
            X.append(a[mask]);Y.append(r['y'][mask]!='STOP');W.append(np.full(mask.sum(),1/mask.sum()))
    x=np.concatenate(X);y=np.concatenate(Y);weights=np.concatenate(W)
    p=make_pipeline(StandardScaler(),LogisticRegression(C=.1,class_weight='balanced'))
    p.fit(x,y,logisticregression__sample_weight=weights*len(weights)/len(X))
    for r in test:
        a,n=feature(r);keep=r['starts']>=15
        prob=p.predict_proba(a[keep])[:,1] if n else np.full(keep.sum(),np.nan)
        for t,s,score in zip(r['starts'][keep],r['y'][keep],prob):
            yield dict(model=name,case=r['case'],time_s=t+2.5,label=s,score=score,n_available=n)


def battery_summary(test):
    rows=[]
    for r in test:
        for j,ch in enumerate(CH):
            if not r['good'][j]:continue
            for state in ('CAL','RUN','STOP'):
                keep=r['cal'] if state=='CAL' else np.char.startswith(r['y'],state)
                if keep.any():
                    rows.append(dict(case=r['case'],ch=ch,state=state,windows=keep.sum(),
                        rms_uv=np.median(r['battery_uv'][keep,j]),
                        relative_db=np.median(r['x'][0,keep,j,np.searchsorted(F,42230)])))
    return pd.DataFrame(rows)


def plot(pred):
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,ax=plt.subplots(2,3,figsize=(13,6.5),sharex=True,sharey=True,layout='constrained')
    for a,(case,g) in zip(ax.flat,pred.groupby('case')):
        nominal=g[g.model=='71Hz_signed']
        for v in nominal.itertuples():
            if v.label.startswith('RUN'): a.axvspan(v.time_s-2.5,v.time_s+2.5,color='#ce8745',alpha=.17,lw=0)
        for name,color in [('battery_42.23k','#757575'),('71Hz_signed','#267183'),('311Hz_signed','#497d47'),
                           ('1011Hz_signed','#a25a38'),('3001Hz_signed','#71558a')]:
            b=g[g.model==name];a.plot(b.time_s,b.score,lw=1.1,label=name,color=color)
        a.axhline(.5,color='.3',ls=':',lw=.8);a.set(title=case,ylim=(-.02,1.02),xlabel='采集时间 (s)');a.grid(alpha=.2)
    ax[0,0].legend(fontsize=8,ncol=2)
    fig.supylabel('RUN 判别分数（非实际概率）')
    fig.suptitle('11.11 选频与训练 → 11.12 回放｜排除 CH8、CH11｜橙底为稳定运行窗')
    fig.savefig(OUT/'band_rms_replay.png',dpi=150);plt.close(fig)


def plot_examples(test,cand):
    # Keep the battery transfer and the highest-ranked CH6 enhancement in its width.
    v=cand[(cand.width==1011)&(cand.ch==6)&(cand.training_db>0)].iloc[0]
    fig,ax=plt.subplots(2,3,figsize=(13,6.5),sharex=True,sharey='row',layout='constrained')
    rows=[]
    for j,d in enumerate((2,3,4)):
        for case in (f'{d}m1',f'back{d}'):
            r=next(r for r in test if r['case']==case)
            if not r['good'][int(v.j)]:continue
            t=r['starts']+2.5
            is_back=case.startswith('back')
            if not is_back:
                for at in t[np.char.startswith(r['y'],'RUN')]:
                    for a in ax[:,j]:a.axvspan(at-2.5,at+2.5,color='#ce8745',alpha=.17,lw=0)
            for i,y in enumerate((r['battery_uv'][:,int(v.j)],r['x'][2,:,int(v.j),int(v.k)])):
                ax[i,j].plot(t,y,lw=1.25,marker='.',ms=4,color='#707276' if is_back else '#267183',
                             label='全程停泵' if is_back else '启停记录')
            rows.extend(dict(case=case,time_s=t0,label=y,battery_uv=b,enhancement_db=e)
                        for t0,y,b,e in zip(t,r['y'],r['battery_uv'][:,int(v.j)],r['x'][2,:,int(v.j),int(v.k)]))
        ax[0,j].set_title(f'{d} m');ax[1,j].set_xlabel('各自采集时间 (s)')
    for a in ax.flat:a.grid(alpha=.2)
    for a in ax[1]:a.axhline(v.threshold_db,color='.4',ls=':',lw=.7)
    ax[0,0].set_ylabel('42.23 kHz 带内 RMS (µV)')
    ax[1,0].set_ylabel(f'{v.hz/1000:g} kHz 邻域 (dB)')
    ax[0,0].legend(fontsize=8)
    fig.suptitle('普通通道 CH6：电池频带对照与水泵局部增强\n橙底为启停记录稳定运行窗；下排相对各自停泵参考，虚线为训练单带阈值')
    fig.savefig(OUT/'ch6_bands_vs_stop.png',dpi=150);plt.close(fig)
    pd.DataFrame(rows).to_csv(OUT/'ch6_bands_timeline.csv',index=False,encoding='utf-8-sig')


def main():
    OUT.mkdir(exist_ok=True)
    rec=list(records());train=[r for r in rec if r['date']=='20261111'];test=[r for r in rec if r['date']=='20261112']
    all_candidates=[];detail=[];pred=[]
    battery=pd.DataFrame({'j':np.arange(len(CH)),'k':np.searchsorted(F,42230)})
    pred.extend(fit_model(train,test,battery,0,'battery_42.23k'))
    battery_summary(test).to_csv(OUT/'battery_band_levels.csv',index=False,encoding='utf-8-sig')
    for w,width in enumerate(WIDTHS):
        cand=select(train,w);all_candidates.append(cand)
        detail.extend(state_rows(test,cand,w))
        for name,features in [('signed',cand.head(6)),('enhance',cand[cand.training_db>0].head(6))]:
            if len(features):pred.extend(fit_model(train,test,features,w,f'{width}Hz_{name}'))
    all_candidates=pd.concat(all_candidates)
    all_candidates.to_csv(OUT/'training_candidates.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(detail).to_csv(OUT/'test_single_bands.csv',index=False,encoding='utf-8-sig')
    p=pd.DataFrame(pred)
    p.to_csv(OUT/'replay.csv',index=False,encoding='utf-8-sig')
    m=p[p.label!='UNKNOWN'].copy()
    m['state']=np.where(m.label.str.startswith('RUN'),'RUN','STOP')
    m['correct']=m.score.notna()&((m.score>=.5)==m.state.eq('RUN'))
    summary=m.groupby(['model','state']).correct.agg(['sum','size'])
    summary.to_csv(OUT/'summary.csv',encoding='utf-8-sig')
    m.groupby(['model','case','state']).correct.agg(['sum','size']).to_csv(OUT/'by_file.csv',encoding='utf-8-sig')
    plot(p);plot_examples(test,all_candidates)
    print(summary.to_string())


if __name__=='__main__':main()
