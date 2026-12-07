"""Separate whole-record detector identity from single-frequency channel identity."""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from channel_frequency_fingerprint import ROOT, aligned, anonymous, pool, reference

OUT=ROOT/'analysis/device_frequency_specificity_20261125'
DEVICES=['TC1','TC2']
COMMON=[c for c in range(1,13) if c!=8]


def scores(q,templates):
    named={}; blind={}
    for name,full in templates.items():
        ref=full.loc[COMMON]
        _,error=aligned(q,ref)
        named[name]=error.abs().median()
        s,i,j=anonymous(q.to_numpy(),ref.to_numpy())
        blind[name]=100*np.mean(abs(np.log(q.to_numpy()[i]/(s*ref.to_numpy()[j]))))
    return named,blind


def run(d):
    record_rows=[]; single_rows=[]
    for day,test in d.groupby('day'):
        train=d[(d.day!=day)&d.cohort.isin(DEVICES)]
        refs={tc:reference(train[train.detector==tc]) for tc in DEVICES}
        absolute=train.groupby(['detector','day','ch']).hz.median().groupby(['detector','ch']).median()
        # Retain TC1 CH8 but do not fabricate a stable TC2 CH8 prototype.
        absolute=absolute.loc[[(tc,c) for tc,ref in refs.items() for c in ref.index]]
        values=absolute.to_numpy(); labels=list(absolute.index)
        for record,g in test.groupby('record'):
            info=g.iloc[0]; q=g.set_index('ch').hz.sort_index()
            named,blind=scores(q,refs)
            named_pick=min(named,key=named.get); blind_pick=min(blind,key=blind.get)
            ref=refs[blind_pick];s,i,j=anonymous(q.to_numpy(),ref.to_numpy())
            pred=dict(zip(q.index[i],ref.index[j]))
            record_rows.append(dict(record=record,cohort=info.cohort,truth=info.detector,day=day,
                named_TC1=named['TC1'],named_TC2=named['TC2'],named_device=named_pick,
                anonymous_TC1=blind['TC1'],anonymous_TC2=blind['TC2'],anonymous_device=blind_pick,
                supported=len(q),joint_correct=sum(c==p and blind_pick==info.detector for c,p in pred.items())))
            for ch,f in q.items():
                dist=abs(np.log(f/values)); rank=np.argsort(dist)
                best=labels[rank[0]]; second=labels[rank[1]]
                slot=absolute.xs(ch,level='ch')
                slot_pick=abs(np.log(f/slot)).idxmin() if len(slot)==2 else ''
                single_rows.append(dict(record=record,cohort=info.cohort,day=day,device=info.detector,ch=ch,hz=f,
                    pred_device=best[0],pred_ch=best[1],second_device=second[0],second_ch=second[1],
                    correct=best==(info.detector,ch),margin_pct=100*(dist[rank[1]]-dist[rank[0]]),
                    slot_device=slot_pick,slot_correct=slot_pick==info.detector,
                    joint_device=blind_pick,joint_ch=pred.get(ch,0),
                    joint_correct=blind_pick==info.detector and pred.get(ch,0)==ch))
    return pd.DataFrame(record_rows),pd.DataFrame(single_rows)


def output(d,r,c):
    r.to_csv(OUT/'device_trials.csv',index=False,encoding='utf-8-sig')
    c.to_csv(OUT/'channel_trials.csv',index=False,encoding='utf-8-sig')
    history=c[c.cohort.isin(DEVICES)]
    stats=history.groupby(['device','ch']).agg(n=('hz','size'),min_hz=('hz','min'),max_hz=('hz','max'),
        single_correct=('correct','sum'),joint_correct=('joint_correct','sum'),
        slot_correct=('slot_correct','sum'),slot_testable=('slot_device',lambda x:(x!='').sum())).reset_index()
    stats=stats.merge(history.groupby(['device','ch']).day.nunique().rename('days').reset_index())
    stats['single_pct']=100*stats.single_correct/stats.n
    stats['joint_pct']=100*stats.joint_correct/stats.n
    stats.to_csv(OUT/'specificity_24.csv',index=False,encoding='utf-8-sig')
    wrong=history[~history.correct].groupby(['device','ch','pred_device','pred_ch']).size().rename('count').reset_index()
    wrong.to_csv(OUT/'single_confusions.csv',index=False,encoding='utf-8-sig')
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,axes=plt.subplots(2,1,figsize=(13,8),sharex=True,layout='constrained')
    for offset,tc,color in [(-.19,'TC1','#287288'),(.19,'TC2','#b46a39')]:
        s=stats[stats.device==tc].set_index('ch').reindex(range(1,13))
        x=s.index.to_numpy()+offset
        axes[0].errorbar(x,(s.min_hz+s.max_hz)/2000,yerr=(s.max_hz-s.min_hz)/2000,fmt='o',capsize=4,color=color,label=tc)
        axes[1].bar(x,s.single_pct,width=.36,color=color,label=tc)
        for xx,row in zip(x,s.itertuples()):
            if np.isfinite(row.n):axes[1].text(xx,row.single_pct+2,f'{int(row.single_correct)}/{int(row.n)}',ha='center',fontsize=8)
    axes[0].set(ylabel='原始基频 (kHz)',title='各通道名下的已确认基频范围（不含 TC2 5.12）')
    axes[1].set(ylabel='正确找回 设备+通道 (%)',title='只给一根基频，不给设备、不提供同记录其他通道',
                xlabel='真实采集通道号',ylim=(0,116),xticks=range(1,13))
    for ax in axes:ax.grid(axis='y',alpha=.2);ax.legend(ncol=2,loc='upper right')
    fig.savefig(OUT/'channel_specificity.png',dpi=150);plt.close(fig)
    print(r.groupby(['cohort','truth','named_device','anonymous_device']).size().to_string())
    print(stats.round(2).to_string(index=False))
    print(c.groupby('cohort')[['correct','joint_correct']].agg(['size','sum']).to_string())


def main():
    OUT.mkdir(exist_ok=True)
    d=pool();r,c=run(d);output(d,r,c)


if __name__=='__main__':main()
