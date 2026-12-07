"""Describe nominal run-window voltage means and energy, without CH8/CH11."""
import json

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from narrowband_transfer_pump import ROOT, labels

OUT=ROOT/'analysis/pump_run_moments_energy_20261126'
CH=[1,2,3,4,5,6,7,9,10,12]
BANDS={'5_100Hz':(5,99),'100Hz_1k':(100,999),'1_20k':(1000,19999),'20_80k':(20000,79999),
       '80_200k':(80000,200000),'101577_1011Hz':(101072,102082),'117497_311Hz':(117342,117652)}


def groups():
    for date in ('20261111','20261112'):
        folders=ROOT/'experiments'/f'{date}_pump'/'cache'
        for folder in sorted(folders.iterdir()):
            if not folder.is_dir() or (date=='20261111' and folder.name=='back'):continue
            m=json.loads((folder/'metadata.json').read_text(encoding='utf8'))
            with np.load(folder/'features.npz') as z:
                ix=np.flatnonzero(z['epoch_counts']==5)
                p=z['epoch_psd'];dc=z['slow_mean'];ac=z['broadband_rms']
            t=ix*5; ref=(t>=5)&(t<15)
            assert ref.sum()==2
            truth,_=labels(folder.name,date,t,m['duration_s'],guard=0)
            truth[t<15]='CAL'
            for ch in CH:
                h=m['health'][ch-1];assert h['channel_index']==ch
                if h['automatic_bad'] or h['automatic_suspect']:continue
                u=dc[t[:,None]*10+np.arange(50),ch-1].astype('float64')
                a=ac[t[:,None]*10+np.arange(50),ch-1].astype('float64')
                power=np.mean(a*a,axis=1)+u.var(axis=1)
                voltage=u.mean(axis=1); reference_dc=np.median(voltage[ref]);refp=np.median(power[ref])
                row=pd.DataFrame(dict(date=date,case=folder.name,ch=ch,start_s=t,state=truth,
                    mean_v=voltage,mean_uv=(voltage-reference_dc)*1e6,rms_mv=np.sqrt(power)*1000,
                    total_db=10*np.log10(power/refp)))
                for name,(lo,hi) in BANDS.items():
                    power=p[ix,ch-1,lo:hi+1].sum(axis=1,dtype='float64')
                    row[name]=10*np.log10(np.maximum(power,1e-30)/max(np.median(power[ref]),1e-30))
                    if name in ('101577_1011Hz','117497_311Hz'):row[name+'_rms_uv']=np.sqrt(power)*1e6
                yield row


def contrast(d):
    metrics=['mean_uv','total_db',*BANDS]
    out=[]
    for (date,case,ch),g in d.groupby(['date','case','ch']):
        for tag,mask in [('RUN',g.state.str.startswith('RUN')),('RUN30',g.state=='RUN30'),
                         ('RUN50',g.state=='RUN50'),('STOP',g.state=='STOP')]:
            x=g[mask]
            if x.empty:continue
            for k in metrics:
                out.append(dict(date=date,case=case,ch=ch,state=tag,feature=k,windows=len(x),
                                shift=x[k].median(),p05=x[k].quantile(.05),p95=x[k].quantile(.95),
                                delta_vs_scored_stop=x[k].median()-g[g.state=='STOP'][k].median()
                                if tag.startswith('RUN') and (g.state=='STOP').any() else np.nan))
    return pd.DataFrame(out)


def plot(d):
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,axs=plt.subplots(4,3,figsize=(14,9),sharex=True,sharey='row',layout='constrained')
    labels_=dict(mean_uv='相对均值 (µV)',total_db='宽带能量变化 (dB)',
                 **{'117497_311Hz':'117.497 kHz 邻域 (dB)','101577_1011Hz':'101.577 kHz 邻域 (dB)'})
    for i,dist in enumerate((2,3,4)):
        dyn=d[d.case==f'{dist}m1'];ctrl=d[d.case==f'back{dist}']
        for j,key in enumerate(labels_):
            a=axs[j,i]
            for x in dyn[dyn.state.str.startswith('RUN')].itertuples():a.axvspan(x.start_s,x.start_s+5,color='#c88352',alpha=.15,lw=0)
            for g,c,l in [(ctrl,'#808082','全程停泵'),(dyn,'#24768a','启停记录')]:
                a.plot(g.start_s+2.5,g[key],'.-',ms=4,lw=1.15,color=c,label=l)
            a.axhline(0,color='.5',ls=':',lw=.7);a.set_xlim(0,165);a.grid(alpha=.2)
            if i==0:a.set_ylabel(labels_[key])
            if j==0:a.set_title(f'{dist} m')
            if j==3:a.set_xlabel('各自采集时间 (s)')
    axs[0,0].legend(fontsize=8)
    fig.suptitle('11.12 水泵 · CH5 · 均值、宽带能量和候选窄带\n橙底为启停记录名义运行窗；各线均相对自身 5–15 秒停泵参考',fontsize=14)
    fig.savefig(OUT/'ch5_mean_energy_vs_stop.png',dpi=155);plt.close(fig)


def elapsed_match(d):
    frames=[]
    for dist in (2,3,4):
        run=d[(d.case==f'{dist}m1')&d.state.str.startswith('RUN')]
        stop=d[d.case==f'back{dist}']
        x=run.merge(stop,on=['ch','start_s'],suffixes=('_run','_stop'),validate='one_to_one')
        frames.append(pd.DataFrame(dict(distance_m=dist,ch=x.ch,start_s=x.start_s,
            run_80_200k_db=x['80_200k_run'],control_80_200k_db=x['80_200k_stop'],
            run_minus_control_db=x['80_200k_run']-x['80_200k_stop'])))
    pd.concat(frames).to_csv(OUT/'elapsed_matched_high_band.csv',index=False,encoding='utf-8-sig')


def main():
    OUT.mkdir(exist_ok=True)
    d=pd.concat(groups(),ignore_index=True)
    d.to_csv(OUT/'windows.csv',index=False,encoding='utf-8-sig')
    c=contrast(d);c.to_csv(OUT/'file_contrasts.csv',index=False,encoding='utf-8-sig')
    run=c[(c.state=='RUN')&~c.case.str.startswith('back')]
    s=run.groupby(['date','ch','feature'])['shift'].agg(n='size',positive=lambda x:(x>0).sum(),median='median',min='min',max='max')
    s.to_csv(OUT/'direction_summary.csv',encoding='utf-8-sig')
    elapsed_match(d[d.date=='20261112'])
    plot(d[(d.date=='20261112')&(d.ch==5)])
    out=c[(c.date=='20261112')&(c.ch==5)&c.state.isin(['RUN','STOP'])]
    print(out.pivot(index=['case','state'],columns='feature',values='shift').round(4).to_string())


if __name__=='__main__':main()
