"""Separate within-stage high-band trends from between-record background levels."""
import json

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import theilslopes

from narrowband_transfer_pump import ROOT

OUT=ROOT/'analysis/highband_drift_timescales_20261126'
BACKGROUND=ROOT/'analysis/highband_background_comparison_20261126'
SOURCE=ROOT/'analysis/pump_run_moments_energy_20261126'
HIGH='80_200k'
TC2_COMMON=[1,3,9]


def stable_segments(windows):
    chosen=windows[windows.ch.isin(TC2_COMMON)]
    grouped=chosen.groupby(['date','case','start_s','state'],as_index=False).agg(db=(HIGH,'median'),n_ch=('ch','size'))
    assert (grouped.n_ch==len(TC2_COMMON)).all()
    out=[]
    for (date,case),g in grouped.groupby(['date','case']):
        g=g.sort_values('start_s')
        seg=(g.state.ne(g.state.shift())|g.start_s.diff().ne(5)).cumsum()
        for _,v in g.groupby(seg):
            state=v.state.iloc[0]
            if state not in ('RUN30','RUN50','STOP') or len(v)<3:continue
            power=v.db.to_numpy()
            delta=np.diff(power)
            # Preserve chronological order: the slope routine can sort its inputs in place.
            slope=theilslopes(power.copy(),v.start_s.to_numpy(copy=True)).slope
            out.append(dict(date=date,case=case,state=state,begin_s=v.start_s.iloc[0],end_s=v.start_s.iloc[-1]+5,
                windows=len(v),slope_db_min=60*slope,
                end_minus_start_db=power[-1]-power[0],up_steps=(delta>0).sum(),down_steps=(delta<0).sum()))
    return grouped,pd.DataFrame(out)


def initial_levels(windows):
    rows=[]
    for (day,case),_ in windows.groupby(['date','case']):
        p=ROOT/'experiments'/f'{day}_pump'/'cache'/case
        m=json.loads((p/'metadata.json').read_text(encoding='utf8'))
        with np.load(p/'features.npz') as z:
            assert np.all(z['epoch_counts'][1:3]==5)
            bands=z['epoch_psd'][1:3,np.array(TC2_COMMON)-1,80000:200001].sum(-1,dtype='float64')
        val=np.sqrt(np.median(bands,axis=0))*1000
        rows.append(dict(date=day,case=case,start_time_utc=m['wf_start_time'],band_rms_mv=np.median(val),
                     **{f'ch{ch}_mv':v for ch,v in zip(TC2_COMMON,val)}))
    return pd.DataFrame(rows).sort_values('start_time_utc')


def tank_series():
    d=pd.read_csv(BACKGROUND/'file_metrics.csv');d=d[d.group.str.startswith('tank')]
    s=pd.read_csv(ROOT/'analysis/tank_narrowband_20261125/records.csv',usecols=['file','group','start'])
    d=d.merge(s,left_on='case',right_on='file',validate='one_to_one',suffixes=('','_setup'))
    out=[]
    for setup,g in d.groupby('group_setup'):
        g=g.sort_values('start');diff=np.diff(g.high_rms_mv)
        out.append(dict(group=g.group.iloc[0],setup=setup,day=g.start.iloc[0][:10],records=len(g),
            first_mv=g.high_rms_mv.iloc[0],last_mv=g.high_rms_mv.iloc[-1],up_steps=(diff>0).sum(),down_steps=(diff<0).sum(),
            last_minus_first_db=20*np.log10(g.high_rms_mv.iloc[-1]/g.high_rms_mv.iloc[0])))
    return pd.DataFrame(out)


def spectral_changes():
    cols=['ac','80_200k','20_80k','1_20k','100_1k','20_100']
    rows=[]
    for file in sorted(BACKGROUND.glob('*_bands.npz')):
        with np.load(file) as z:
            v=z['x'];idx=[i for i,c in enumerate(z['channels']) if c in (2,3,5,6,7,9,10,12)]
        assert len(idx)==8
        initial=np.median(v[10:30,idx,1:],axis=0);late=np.median(v[70:90,idx,1:],axis=0)
        delta=np.median(10*np.log10(late/initial),axis=0)
        rows.append(dict(case=file.stem.removesuffix('_bands'),**dict(zip(cols,delta))))
    return pd.DataFrame(rows)


def plot(ts,initial):
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,axs=plt.subplots(2,2,figsize=(12,7),layout='constrained')
    for date,col in zip((20261111,20261112),range(2)):
        a=axs[0,col];g=ts[ts.date==date]
        for case,q in g.groupby('case'):
            q=q.sort_values('start_s')
            if case.startswith('back'):
                a.plot(q.start_s+2.5,q.db,label=case,color='.5',alpha=.65)
                continue
            a.plot(q.start_s+2.5,q.db,label=case,lw=.8,alpha=.65)
            pts=q[q.state.str.startswith('RUN')]
            a.scatter(pts.start_s+2.5,pts.db,s=12,zorder=3)
        a.axhline(0,color='.6',lw=.6);a.set(title=f'{str(date)[4:]}：记录内变化（实点为稳定运行窗）',
            xlabel='本文件采集经过时间 (s)',ylabel='相对本文件 5–15 s (dB)');a.legend(fontsize=7,ncol=3)
        a=axs[1,col];g=initial[initial.date==date].copy()
        t=pd.to_datetime(g.start_time_utc)+pd.Timedelta(hours=8)
        x=(t-t.iloc[0]).dt.total_seconds()/60
        a.plot(x,g.band_rms_mv,'o-',color='#246d7d',lw=1.3)
        for i,r in enumerate(g.itertuples()):a.annotate(r.case,(x.iloc[i],r.band_rms_mv),xytext=(4,6),textcoords='offset points',fontsize=8)
        a.set(title=f'{str(date)[4:]}：按当天采集顺序比较各文件起点',xlabel=f'相对当天首条 {t.iloc[0]:%H:%M:%S} (min)',
              ylabel='各文件 5–15 s 带内 RMS (mV)')
    for a in axs.flat:a.grid(alpha=.2)
    fig.suptitle('80–200 kHz 两个时间尺度不能混为一谈｜TC2 固定 CH1、CH3、CH9')
    fig.savefig(OUT/'drift_timescales.png',dpi=150);plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    w=pd.read_csv(SOURCE/'windows.csv',dtype={'case':str})
    ts,s=stable_segments(w);levels=initial_levels(w);tank=tank_series();energy=spectral_changes()
    for name,d in [('within_stable_segments',s),('pump_initial_levels',levels),('tank_same_setup_order',tank),
                   ('background_spectral_changes',energy)]:d.to_csv(OUT/f'{name}.csv',index=False,encoding='utf-8-sig')
    s['is_run']=s.state.str.startswith('RUN')
    print(s.groupby(['date','is_run']).slope_db_min.agg(n='size',up=lambda x:(x>0).sum(),down=lambda x:(x<0).sum(),median='median').to_string())
    print(s[s.slope_db_min<0].round(6).to_string(index=False))
    print(levels.round(6).to_string(index=False));print(energy.round(6).to_string(index=False))
    print('Tank within-settings decreases:',tank.down_steps.sum(),'of',tank[['up_steps','down_steps']].sum().sum())
    plot(ts,levels)


if __name__=='__main__':main()
