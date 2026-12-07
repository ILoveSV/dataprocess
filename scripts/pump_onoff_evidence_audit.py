"""Reconcile existing pump holdout scores and audit frozen narrowband candidates."""
import json

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from narrowband_transfer_pump import DEST as SOURCE, ROOT, CASES, labels, load_nov

OUT=ROOT/'analysis/pump_onoff_evidence_20261126'


def model_replay(train,test,features):
    def select(r):
        return r['x'][:,features.ch.to_numpy()-1,features['index'].to_numpy()]
    masks=[(r['starts']>=15)&(r['y']!='UNKNOWN') for r in train]
    x=np.concatenate([select(r)[use] for r,use in zip(train,masks)])
    y=np.concatenate([r['y'][use]!='STOP' for r,use in zip(train,masks)])
    w=np.concatenate([np.full(use.sum(),1/use.sum()) for use in masks])
    model=make_pipeline(StandardScaler(),LogisticRegression(C=.1,class_weight='balanced'))
    model.fit(x,y,logisticregression__sample_weight=w*len(w)/len(train))
    out=[]
    for r in test:
        keep=r['starts']>=15
        truth,_=labels(r['case'],r['date'],r['starts'],r['meta']['duration_s'],guard=0)
        pred=model.predict(select(r)[keep])
        out.extend(dict(case=r['case'],end_s=t+5,truth=y,pred_run=p)
                   for t,y,p in zip(r['starts'][keep],truth[keep],pred))
    return pd.DataFrame(out)


def replay_events(timeline,n_confirm):
    matches=[]; alarms=[]
    for case,g in timeline.groupby('case'):
        state=False; streak=0; changes=[]
        for r in g.sort_values('end_s').itertuples():
            streak=streak+1 if r.pred_run!=state else 0
            if streak==n_confirm:
                state=bool(r.pred_run);streak=0
                changes.append((r.end_s,state))
        target=[]; former=False
        for t,s in CASES.get(case,(None,[]))[1]:
            current=s!='STOP'
            if current!=former:target.append((t,current))
            former=current
        taken=set()
        for ti,(t,s) in enumerate(target):
            next_event=target[ti+1][0] if ti+1<len(target) else np.inf
            j=next((i for i,(at,label) in enumerate(changes) if i not in taken and label==s
                    and t<at<=t+20 and at<=next_event),None)
            if j is not None:taken.add(j)
            matches.append(dict(case=case,nominal_s=t,target='RUN' if s else 'STOP',
                observed_through_s=g.end_s.max(),matched=j is not None,
                confirmation_s=changes[j][0] if j is not None else np.nan))
        alarms.extend(dict(case=case,time_s=t,state='RUN' if s else 'STOP',matched=i in taken)
                      for i,(t,s) in enumerate(changes))
    return pd.DataFrame(matches),pd.DataFrame(alarms,columns=['case','time_s','state','matched'])


def main():
    OUT.mkdir(exist_ok=True)
    locked=pd.DataFrame(json.loads((SOURCE/'model_CH8_diagnostic.json').read_text())['features'])
    x=pd.read_csv(SOURCE/'candidate_state_results.csv',dtype={'date':str})
    x=x[(x.date=='20261112')&(x['mask']=='guard0')].copy()
    x['binary']=np.where(x.state=='STOP','STOP','RUN')
    x['group']=np.select([x.key.str.contains('_back'),x.state=='STOP'],['dedicated STOP','dynamic STOP'],'dynamic RUN')
    x.groupby(['rank','ch','frequency_hz','binary','group','good_channel'])[['windows','correct']].sum().to_csv(
        OUT/'single_band_holdout.csv',encoding='utf-8-sig')
    old=pd.read_csv(SOURCE/'model_timeline.csv')
    old=old[(old.model=='CH8_diagnostic')&old.key.str.startswith('20261112_')&(old.start_s>=15)].copy()
    old=old.assign(case=old.key.str.replace('20261112_','',regex=False),pred_run=old.predicted.eq('RUN'))
    records=load_nov()
    train=[r for r in records if r['date']=='20261111'];test=[r for r in records if r['date']=='20261112']
    candidates={'six_locked_refit_no_cal':locked,'3990_only_no_cal':locked.iloc[[0]],
                '6580_only_no_cal':locked.iloc[[1]],'six_without_3990_no_cal':locked.iloc[1:],
                'six_without_6580_no_cal':locked.drop(index=1)}
    replays={'six_original':old}
    replays.update({k:model_replay(train,test,v) for k,v in candidates.items()})
    comparisons=[]
    for name,g in replays.items():
        if name=='six_original':
            keys={(r['case'],float(t)):y for r in test for t,y in zip(r['starts']+5,
                 labels(r['case'],r['date'],r['starts'],r['meta']['duration_s'],guard=0)[0])}
            g=g.assign(truth=[keys[(r.case,r.end_s)] for r in g.itertuples()])
        for state in ('STOP','RUN30','RUN50'):
            s=g[g.truth==state]
            comparisons.append(dict(model=name,state=state,n=len(s),correct=(s.pred_run==(state!='STOP')).sum()))
    pd.DataFrame(comparisons).to_csv(OUT/'fixed_ch8_comparison.csv',index=False,encoding='utf-8-sig')
    for name in ('six_original','six_locked_refit_no_cal'):
        for n in (1,2):
            m,e=replay_events(replays[name],n)
            m.to_csv(OUT/f'{name}_confirm{n}_event_matches.csv',index=False,encoding='utf-8-sig')
            e.to_csv(OUT/f'{name}_confirm{n}_all_switches.csv',index=False,encoding='utf-8-sig')
            print(name,n,'events',m.groupby('target').matched.agg(['sum','size']).to_dict(),'extra',(~e.matched).sum())
    print(pd.DataFrame(comparisons).to_string(index=False))


if __name__=='__main__':main()
