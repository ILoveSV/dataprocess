"""Plot a single, continuous 80 s powered-STOP acquisition at original sample rate."""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.fft import rfft
from scipy.signal.windows import hann

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'analysis/pump_fundamental_drift_80s'
SOURCE=Path('D:/Lab/raw/raw/11.12/back3/20261112220828.559891-1.tdms')
N=400_000
LENGTH=80
WIN=hann(N,sym=False)


def estimate(row,anchor):
    power=abs(rfft((row-row.mean())*WIN))**2
    k=round(anchor)
    lo,hi=k-80,k+81
    i=lo+np.argmax(power[lo:hi])
    a,b,c=np.log(np.maximum(power[i-1:i+2],1e-30))
    shift=np.clip(.5*(a-c)/(a-2*b+c),-.5,.5) if a-2*b+c else 0
    snr=10*np.log10(max(power[i],1e-30)/max(np.median(power[lo:hi]),1e-30))
    return (i+shift if snr>=15 and lo<i<hi-1 else np.nan),snr


def main():
    OUT.mkdir(exist_ok=True)
    inv=pd.read_csv(ROOT/'analysis/background_period_inventory/per_record_fundamentals.csv')
    inv=inv[(inv.key==SOURCE.name[:14])&inv.verified].set_index('ch')
    rows=[]
    with TdmsFile.open(SOURCE) as td:
        group,=td.groups(); chans=group.channels()
        if len(chans)!=12:raise ValueError('Unexpected channel count')
        for ch,meta in inv.iterrows():
            c=chans[ch-1]; name=c.properties['NI_ChannelName']
            expected=f'cDAQ9188-1B5105DMod{(ch-1)//4+1}/ai{(ch-1)%4}'
            if name!=expected or not np.isclose(c.properties['wf_increment']*N,1) or len(c)<N*LENGTH:
                raise ValueError(f'Unexpected channel metadata: {name}')
            for start in range(0,LENGTH,4):
                block=c[start*N:(start+4)*N]
                for i,x in enumerate(block.reshape(4,N)):
                    f,snr=estimate(x,meta.frequency_hz)
                    rows.append(dict(ch=ch,time_s=start+i+.5,frequency_hz=f,peak_db_above_local_median=snr))
            print(name,'done',flush=True)
    d=pd.DataFrame(rows)
    p=d.pivot(index='time_s',columns='ch',values='frequency_hz')
    base=p.iloc[:5].median()
    rel=100*(p/base-1)
    standard=inv[inv['shape']=='ordinary'].index
    common=rel[standard].median(axis=1)
    d=d.join(rel.stack().rename('relative_pct'),on=['time_s','ch']).join(common.rename('common_pct'),on='time_s')
    d.to_csv(OUT/'tracks.csv',index=False,encoding='utf-8-sig')
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,axes=plt.subplots(3,1,figsize=(13,9.5),sharex=True,layout='constrained')
    colors=plt.get_cmap('tab20',12)
    for i,ch in enumerate(p.columns):
        style='--' if ch not in standard else '-'
        for ax,v in zip(axes,[p[ch]/1000,rel[ch],rel[ch]-common]):
            ax.plot(v.index,v,color=colors(i),ls=style,lw=1.25,label=f'CH{ch:02}')
    axes[0].set(ylabel='基频 (kHz)',title='A. 各通道跟踪自身基频，不把最大谐波当基频')
    axes[0].legend(ncol=6,fontsize=9,loc='upper center',bbox_to_anchor=(.5,-.03))
    mid,=axes[1].plot(common.index,common,color='#191919',lw=2.4,label='普通通道变化的中位数')
    axes[1].set(ylabel='相对基频变化 (%)',title='B. 每路相对自身前5秒基频中位数')
    axes[1].legend(handles=[mid],loc='upper right')
    axes[2].axhline(0,color='.55',lw=.7)
    axes[2].set(ylabel='与共同趋势之差 (百分点)',xlabel='采集开始后的时间 (s)',
                title='C. 去掉共同变化后，观察各路剩余漂移')
    for ax in axes:ax.set_xlim(0,80);ax.grid(alpha=.23)
    fig.suptitle('11.12 水泵 TC2 · 3 m · 通电停泵背景 · 单次连续采集前80秒\n'
                 '每点对应1秒原采样率谱窗；CH8无确认基频，不画；CH11虚线仅诊断',fontsize=14)
    fig.savefig(OUT/'drift_80s.png',dpi=155);plt.close(fig)
    print('Missing windows:',p.isna().sum().to_dict())
    print(pd.DataFrame({'first5_hz':base,'last5_hz':p.iloc[-5:].median(),
                        'first_last_pct':100*(p.iloc[-5:].median()/base-1)}).round(4).to_string())
    print('Common last5 pct:',common.iloc[-5:].median(),'range:',common.min(),common.max())


if __name__=='__main__':main()
