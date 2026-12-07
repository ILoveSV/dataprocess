"""Date-held-out channel fingerprint audit from existing confirmed fundamentals."""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'analysis/channel_frequency_fingerprint_20261125'


def aligned(query,ref):
    ratio=(query/ref).dropna()
    scale=ratio.median()
    return scale,100*(ratio/scale-1)


def anonymous(values,template):
    """Joint common scale and one-to-one assignment under absolute log loss."""
    diff=np.log(values)[:,None]-np.log(template)[None,:]
    best=None
    for s in np.unique(diff):
        cost=np.abs(diff-s)
        i,j=linear_sum_assignment(cost)
        value=cost[i,j].sum()
        if best is None or value<best[0]:
            best=(value,s,i,j)
    _,s,i,j=best
    return np.exp(s),i,j


def reference(train):
    day=train.groupby(['day','ch']).hz.median().unstack()
    # A useful template must have observations on at least half of the training dates.
    day=day.loc[:,day.count()>=np.ceil(len(day)/2)]
    day=day.div(day.median(axis=1),axis=0)
    return day.median().dropna()*7000


def pool():
    h=pd.read_csv(ROOT/'analysis/background_period_inventory/per_record_fundamentals.csv')
    h=h[h.verified].rename(columns={'frequency_hz':'hz','key':'record'}).copy()
    h['cohort']=np.where((h.detector=='TC2')&(h.day=='2026-05-12'),'TC2 early',h.detector)
    s=pd.read_csv(ROOT/'analysis/sjq_signal_audit_20261125/channels.csv').rename(
        columns={'f0_hz':'hz','file':'record'})
    s=s.assign(detector='TC1',cohort='SJQ',day='2026-11-24',family='sjq',label=s.condition)
    cols=['record','detector','cohort','day','family','ch','hz','label']
    d=pd.concat([h[cols],s[cols]],ignore_index=True)
    assert not d.duplicated(['record','ch']).any() and (d.hz>0).all()
    return d


def closest_margin(freq,template):
    cost=abs(np.log(freq/template))
    s=cost.sort_values()
    return int(s.index[0]),float(100*(s.iloc[1]-s.iloc[0]))


def run(d):
    recs=[]; channels=[]
    for k,g in d.groupby('record',sort=False):
        r=g.iloc[0]
        train=d[(d.cohort==r.detector)&(d.day!=r.day)]
        ref=reference(train)
        other=reference(d[(d.cohort!=r.detector)&d.cohort.isin(['TC1','TC2'])&(d.day!=r.day)])
        q=g.set_index('ch').hz.sort_index()
        s,err=aligned(q,ref)
        _,wrong=aligned(q,other)
        # Apply the model's documented cohort-level channel availability, not a per-record score filter.
        # All verified observations are passed to the anonymous optimizer, including extra observations.
        ss,i,j=anonymous(q.to_numpy(),ref.to_numpy())
        pred=dict(zip(q.index[i],ref.index[j]))
        recs.append(dict(record=k,day=r.day,family=r.family,cohort=r.cohort,label=r.label,
            verified=len(q),supported=len(err),median_abs_pct=err.abs().median(),
            mean_abs_pct=err.abs().mean(),rms_pct=np.sqrt((err**2).mean()),max_abs_pct=err.abs().max(),
            other_median_abs_pct=wrong.abs().median(),other_n=len(wrong),
            anonymous_correct=sum(c==p for c,p in pred.items()),anonymous_assigned=len(pred),
            aligned_scale=s,anonymous_scale=ss))
        for ch,hz in q.items():
            # Single-unknown trial: externally confirmed other channels fix the scale.
            a=(q.drop(ch)/ref.drop(ch,errors='ignore')).dropna().median()
            single,margin=closest_margin(hz/a,ref)
            channels.append(dict(record=k,day=r.day,cohort=r.cohort,family=r.family,ch=ch,hz=hz,
                residual_pct=err.get(ch,np.nan),supported=ch in ref,anonymous=pred.get(ch,0),
                correct=pred.get(ch,0)==ch,anchored=single,anchored_correct=single==ch,
                anchored_margin_pct=margin))
    return pd.DataFrame(recs),pd.DataFrame(channels)


def plots(d,detail):
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    choices=[('TC1 水泵',d[(d.cohort=='TC1')&(d.family=='pump')],'#276d87'),
             ('TC1 水塔',d[(d.cohort=='TC1')&(d.family=='tank_electric')],'#468553'),
             ('SJQ 两条背景',d[(d.cohort=='SJQ')&(d.label=='背景')],'#ba6035'),
             ('TC2 后期',d[d.cohort=='TC2'],'#754981'),
             ('TC2 5.12',d[d.cohort=='TC2 early'],'#7d7871')]
    fixed=reference(d[d.cohort=='TC1'])
    fig,axes=plt.subplots(3,1,figsize=(12,10),sharex=True,layout='constrained')
    for name,g,col in choices:
        x=g.groupby(['day','ch']).hz.median().unstack().median()
        if name=='TC2 后期':x=x.drop(8,errors='ignore')
        s,e=aligned(x,fixed)
        axes[0].plot(x.reindex(range(1,13))/1000,'o-',label=name,color=col)
        axes[1].plot(x.reindex(range(1,13))/s/1000,'o-',label=name,color=col)
        if name.startswith('TC1') or name.startswith('SJQ'):
            axes[2].plot(e,'o-',label=name,color=col)
    axes[0].set(ylabel='基频 (kHz)',title='原始基频排列：记录组按日期等权');axes[0].legend(ncol=3)
    axes[1].set(ylabel='缩放后的基频 (kHz)',title='向同一个 TC1 模板做共同缩放（保留通道顺序）')
    axes[2].set(ylabel='相对误差 (%)',xlabel='采集通道号',title='放大 TC1 / SJQ 的剩余偏差',xticks=range(1,13))
    axes[2].axhline(0,color='.5',lw=.7)
    for ax in axes:ax.grid(alpha=.2)
    fig.savefig(OUT/'frequency_profiles.png',dpi=150);plt.close(fig)

    fig,axes=plt.subplots(2,2,figsize=(12,9),layout='constrained')
    for ax,(co,g) in zip(axes.flat,detail.groupby('cohort',sort=True)):
        counts=pd.crosstab(g.ch,g.anonymous).reindex(index=range(1,13),columns=range(13),fill_value=0)
        im=ax.imshow(counts.div(counts.sum(axis=1).replace(0,np.nan),axis=0),vmin=0,vmax=1,cmap='Blues')
        for i,j in zip(*np.nonzero(counts.to_numpy())):
            n=counts.iloc[i,j]
            ax.text(j,i,str(n),ha='center',va='center',fontsize=8,color='white' if n>counts.sum(axis=1).iloc[i]/2 else 'black')
        ax.set(title=co,xlabel='匿名匹配输出（0 = 未分配）',ylabel='已知采集通道',xticks=range(13),yticks=range(12),yticklabels=range(1,13))
    fig.colorbar(im,ax=axes.ravel().tolist(),label='各原通道内比例')
    fig.savefig(OUT/'anonymous_confusion.png',dpi=150);plt.close(fig)

    g=d[d.detector=='TC1'].pivot(index=['day','record','cohort','label'],columns='ch',values='hz')
    pairs=g.assign(gap_hz=g[2]-g[7]).reset_index()[['day','record','cohort','label',2,7,'gap_hz']]
    pairs=pairs.rename(columns={2:'ch2_hz',7:'ch7_hz'})
    pairs.to_csv(OUT/'tc1_close_pair.csv',index=False,encoding='utf-8-sig')
    fig,ax=plt.subplots(figsize=(10,4.5),layout='constrained')
    for i,(day,p) in enumerate(pairs.groupby('day')):
        ax.scatter(i+np.linspace(-.14,.14,len(p)),p.gap_hz,s=24,color='#b1633d' if p.cohort.iloc[0]=='SJQ' else '#286e87',alpha=.8)
        ax.plot([i-.23,i+.23],[p.gap_hz.median()]*2,color='#252525',lw=2)
    ax.axhline(0,color='.55',ls='--')
    ax.set(xticks=range(pairs.day.nunique()),xticklabels=sorted(pairs.day.unique()),
           ylabel='CH2 基频 − CH7 基频 (Hz)',title='TC1 相邻基频会互换高低顺序：每点一条记录，黑线为日期中位数')
    ax.grid(axis='y',alpha=.2)
    fig.savefig(OUT/'tc1_close_pair.png',dpi=150);plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    d=pool(); r,c=run(d)
    r.to_csv(OUT/'records.csv',index=False,encoding='utf-8-sig')
    c.to_csv(OUT/'channel_trials.csv',index=False,encoding='utf-8-sig')
    stats=c.groupby(['cohort','day','ch']).agg(n=('ch','size'),correct=('correct','sum'),
        anchored_correct=('anchored_correct','sum'),max_abs_residual_pct=('residual_pct',lambda x:x.abs().max())).reset_index()
    stats.to_csv(OUT/'by_date_channel.csv',index=False,encoding='utf-8-sig')
    r.groupby(['cohort','day']).agg(files=('record','size'),verified=('verified','sum'),
        supported=('supported','sum'),assigned=('anonymous_assigned','sum'),correct=('anonymous_correct','sum'),
        known_median_pct=('median_abs_pct','median'),other_median_pct=('other_median_abs_pct','median')).to_csv(
            OUT/'by_date.csv',encoding='utf-8-sig')
    plots(d,c)
    print(pd.read_csv(OUT/'by_date.csv').to_string(index=False))
    print(c.groupby(['cohort','ch']).agg(n=('ch','size'),correct=('correct','sum'),anchor=('anchored_correct','sum')).unstack().to_string())


if __name__=='__main__':main()
