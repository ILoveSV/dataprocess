"""Compare high-band background level and elapsed-time drift on a common estimator."""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.fft import rfft
from scipy.signal.windows import hann

from narrowband_transfer_extract import ROOT, FS, SIZE

OUT=ROOT/'analysis/highband_background_comparison_20261126'
TANK=ROOT/'analysis/tank_narrowband_20261125'
BATTERY=Path('D:/Lab/raw/海试样件/TC2-电池电源标定/403背景2m')
REGULAR=set(range(1,13))-{8,11}
FILTERS={'band80_200k_v2':slice(8000,20001),'band20_80k_v2':slice(2000,8000),
         'band1_20k_v2':slice(100,2000),'band100_1k_v2':slice(10,100),'band20_100_v2':slice(2,10)}
WIN=hann(SIZE,sym=False)
NORM=2*10/(FS*(WIN@WIN))
GROUPS=['pump_stop','battery_bg','tank_blank','tank_empty','tank_outside']
LABELS=['水泵停泵','电池纯背景','水塔空白','水塔空桶','水塔外侧']


class Bands:
    def __init__(self):
        self.tail=np.empty(0);self.parts=[]

    def push(self,x):
        a=np.r_[self.tail,x];n=len(a)//SIZE;self.tail=a[n*SIZE:].copy()
        if not n:return
        v=a[:n*SIZE].reshape(n,SIZE);mu=v.mean(1);var=v.var(1)
        p=abs(rfft((v-mu[:,None])*WIN,axis=1))**2*NORM;p[:,[0,-1]]*=.5
        self.parts.append(np.column_stack([mu,var,*[p[:,k].sum(1) for k in FILTERS.values()]]))


def raw_band(path, channels):
    dest=OUT/f'{path.stem}_bands.npz'
    if dest.exists():
        with np.load(dest) as z:
            if int(z['bytes'])==path.stat().st_size and np.array_equal(z['channels'],channels):
                return z['x']
    a={ch:Bands() for ch in channels}
    with TdmsFile.open(path) as td:
        group,=td.groups();names=group.channels()
        assert len(names)==12
        for ch in channels:
            c=names[ch-1]
            assert c.properties['NI_ChannelName']==f'cDAQ9188-1B5105DMod{(ch-1)//4+1}/ai{(ch-1)%4}'
            assert np.isclose(c.properties['wf_increment']*FS,1)
        counts={ch:0 for ch in channels}
        for chunk in td.data_chunks():
            for ch in channels:
                part=chunk[group.name][names[ch-1].name]
                x=part[:]
                if not len(x):continue
                assert part.offset==counts[ch] and np.isfinite(x).all()
                counts[ch]+=len(x);a[ch].push(x)
        assert not td.file_status.incomplete_final_segment
        assert all(counts[ch]==len(names[ch-1]) for ch in channels)
    x=np.stack([np.concatenate(a[ch].parts) for ch in channels],axis=1)
    n=len(x)//5
    x=x[:n*5].reshape(n,5,len(channels),-1)
    y=x.mean(axis=1);y[:,:,1]+=x[:,:,:,0].var(axis=1)
    np.savez_compressed(dest,x=y,channels=channels,bytes=path.stat().st_size)
    return y


def tank_band(r,channels):
    j=np.asarray(channels)-1
    with np.load(r.cache) as z:
        p=z['psd'][:,j];n=len(p)
        m=z['mean'][:5*n,j].reshape(n,5,len(j));v=z['variance'][:5*n,j].reshape(n,5,len(j))
        return np.stack([m.mean(1),v.mean(1)+m.var(1),*[p[:,:,k].sum(2,dtype='float64')*10 for k in FILTERS.values()]],axis=-1)


def gather():
    records=[]
    for dist in (2,3,4):
        m=json.loads((ROOT/'experiments/20261112_pump/cache'/f'back{dist}'/'metadata.json').read_text(encoding='utf8'))
        path=Path(m['source']);assert m['bytes']==path.stat().st_size
        c=sorted(ch for ch in REGULAR if not any(m['health'][ch-1][k] for k in ('automatic_suspect','automatic_bad')))
        records.append(('pump_stop',f'back{dist}',str(path),c,raw_band(path,c)))
        print('pump',dist,'done',flush=True)
    for p in sorted(BATTERY.glob('*.tdms')):
        c=sorted(REGULAR);records.append(('battery_bg',p.stem,str(p),c,raw_band(p,c)))
        print('battery',p.name,'done',flush=True)
    assert sum(g[0]=='battery_bg' for g in records)==2
    tank=pd.read_csv(TANK/'records.csv')
    for r in tank[(tank.detector=='TC2')&(tank.medium=='control')].itertuples():
        group='tank_empty' if '空桶' in r.group else 'tank_blank' if '空白' in r.group else 'tank_outside'
        c=sorted(REGULAR.intersection(map(int,r.channels.split(';'))))
        records.append((group,r.file,r.source,c,tank_band(r,c)))
    return records


def report(records):
    primary=sorted(set.intersection(*(set(r[3]) for r in records)))
    print('Common TC2 channels:',primary)
    sums=[];traces=[];long=[]
    names=['mean_v','ac_v2',*FILTERS]
    for g,case,path,channels,x in records:
        starts=np.arange(len(x))*.5
        k=x[:,:,2];shortref=(starts>=2)&(starts<5);later=(starts>=9)&(starts<12)
        assert shortref.sum()==later.sum()==6
        for j,ch in enumerate(channels):
            row=dict(group=g,case=case,source=path,ch=ch,common=ch in primary,duration_s=starts[-1]+.5)
            ref=np.median(k[shortref,j]);late=np.median(k[later,j]);row['short_db']=10*np.log10(late/ref)
            row.update({f'early_{name}':np.median(x[shortref,j,i]) for i,name in enumerate(names)})
            row['long_db']=10*np.log10(np.median(k[(starts>=35)&(starts<45),j])/np.median(k[(starts>=5)&(starts<15),j])) if len(x)>=90 else np.nan
            row['late_db']=10*np.log10(np.median(k[-20:,j])/np.median(k[(starts>=5)&(starts<15),j])) if len(x)>=90 else np.nan
            sums.append(row)
            for t,v in zip(starts,k[:,j]):traces.append(dict(group=g,case=case,ch=ch,start_s=t,band80_200k_v2=v))
            if ch in primary and len(x)>=90:
                db=10*np.log10(k[:,j]/np.median(k[(starts>=5)&(starts<15),j]))
                long.extend(dict(group=g,case=case,ch=ch,time_s=t+.25,db=d) for t,d in zip(starts,db))
    d=pd.DataFrame(sums);d.to_csv(OUT/'channel_file_metrics.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(traces).to_csv(OUT/'halfsec_power.csv',index=False,encoding='utf-8-sig')
    pick=d[d.common].copy();pick['high_rms_mv']=np.sqrt(pick.early_band80_200k_v2)*1000
    pick['rms_mv']=np.sqrt(pick.early_ac_v2)*1000
    for name in FILTERS:
        pick[name.replace('_v2','_rms_mv')]=np.sqrt(pick[f'early_{name}'])*1000
    metrics=['high_rms_mv','rms_mv','short_db','long_db','late_db',*[k.replace('_v2','_rms_mv') for k in FILTERS]]
    f=pick.groupby(['group','case'])[metrics].median().reset_index()
    f.to_csv(OUT/'file_metrics.csv',index=False,encoding='utf-8-sig')
    s=f.groupby('group')[metrics].agg(['size','median','min','max']);s.to_csv(OUT/'group_metrics.csv',encoding='utf-8-sig')
    print(f.groupby('group')[['high_rms_mv','rms_mv','short_db','long_db']].agg(['size','median','min','max']).round(5).to_string())
    print(f[f.group.isin(GROUPS[:2])].round(6).to_string(index=False))
    print('short positive',f.groupby('group').short_db.agg(lambda v:f'{(v>0).sum()}/{len(v)}').to_dict())
    plot(f,pd.DataFrame(long),primary)


def plot(f,long,primary):
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,axs=plt.subplots(1,3,figsize=(15,4.5),layout='constrained')
    cols=['#297b90','#b46341','#6e8c54','#687195','#a7873b']
    for ax,k,label,title in [(axs[0],'high_rms_mv','80–200 kHz 带内 RMS (mV)','同起始时段绝对水平（2–5 s）'),
                             (axs[1],'short_db','晚段相对早段带功率 (dB)','短时变化：9–12 s 对比 2–5 s')]:
        for i,(g,c) in enumerate(zip(GROUPS,cols)):
            y=f[f.group==g][k].to_numpy();x=np.linspace(-.13,.13,len(y)) if len(y)>1 else [0]
            ax.scatter(i+x,y,color=c,s=27,alpha=.8);ax.hlines(np.median(y),i-.24,i+.24,color=c,lw=2)
        ax.set(xticks=range(5),xticklabels=LABELS,ylabel=label,title=title);ax.tick_params(axis='x',labelrotation=20);ax.grid(axis='y',alpha=.2)
    axs[1].axhline(0,color='.5',ls=':',lw=.8)
    for (g,case),v in long.groupby(['group','case']):
        q=v.groupby('time_s').db.median()
        axs[2].plot(q.index,q,label=case if g=='pump_stop' else case[8:14],color=cols[0 if g=='pump_stop' else 1],
                    ls='-' if g=='pump_stop' else '--',lw=1,alpha=.78)
    axs[2].axvspan(5,15,color='.7',alpha=.22);axs[2].axvspan(35,45,color='#6d9154',alpha=.12)
    axs[2].axhline(0,color='.5',ls=':',lw=.8)
    axs[2].set(title='长记录：蓝水泵，橙电池',ylabel='相对本记录 5–15 s (dB)',xlabel='采集经过时间 (s)')
    axs[2].legend(fontsize=7,ncol=2);axs[2].grid(alpha=.2)
    fig.suptitle(f'TC2 的 80–200 kHz 背景对照｜共同可用通道：{", ".join(map(str,primary))}\n每个点一份文件；0.1 秒原速谱，同一口径',fontsize=14)
    fig.savefig(OUT/'background_comparison.png',dpi=155);plt.close(fig)


if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    report(gather())
