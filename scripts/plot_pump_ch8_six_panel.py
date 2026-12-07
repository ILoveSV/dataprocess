"""Plot CH8 six-panel diagnostics for a scheduled run and its matched STOP."""
from pathlib import Path

import numpy as np
from nptdms import TdmsFile

from shape_plots import draw_row, plt

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'analysis/pump_onoff_evidence_20261126'
RAW=Path('D:/Lab/raw/raw/11.12')
N=40_000


def moments(path):
    with TdmsFile.open(path) as td:
        ch,=(c for g in td.groups() for c in g.channels()
             if c.properties['NI_ChannelName']=='cDAQ9188-1B5105DMod2/ai3')
        if not np.isclose(ch.properties['wf_increment']*400_000,1):
            raise ValueError('Unexpected sample rate')
        duration=len(ch)/400_000
        means=[]; rms=[]
        for i in range(0,len(ch)//N,100):
            a=ch[i*N:min(i+100,len(ch)//N)*N].reshape(-1,N)
            if not np.isfinite(a).all():raise ValueError(f'Nonfinite data: {path}')
            means.extend(a.mean(axis=1)*1000)
            rms.extend(a.std(axis=1)*1000)
    return np.asarray(means),np.asarray(rms),duration


def render(case,kind,intervals,events):
    path,=(RAW/case).glob('*.tdms')
    mean,rms,duration=moments(path)
    fig,axes=plt.subplots(1,6,figsize=(20,4.6),layout='constrained')
    draw_row(axes,mean,rms,'CH8','#286d82')
    colors={'STOP':'#75918e','50 Hz':'#d38942','30 Hz':'#72934b'}
    for ax in (axes[0],axes[5]):
        ax.set_xlim(0,duration)
        for start,end,state in intervals:
            ax.axvspan(start,min(end,duration),color=colors[state],alpha=.16,zorder=0)
            if ax is axes[0]:
                ax.text((start+min(end,duration))/2,.98,state,transform=ax.get_xaxis_transform(),
                        va='top',ha='center',fontsize=8)
        for at in events:ax.axvline(at,ls='--',lw=.7,color='.37',alpha=.8)
    fig.suptitle(f'11.12 水泵 · TC2 CH8 (Mod2/ai3) · 4 m · {kind}',fontsize=16)
    fig.supxlabel(f'{path.name} | {duration:.3f} s | {len(mean)} 个完整 0.1 s 窗 | 自动缩放，不删除极端点。'
                  ' 着色为名义稳定段，虚线为手操计划时刻。',fontsize=10)
    fig.savefig(OUT/f'tc2_ch8_{case}_six_panel.png',dpi=165);plt.close(fig)
    t=(np.arange(len(mean))+.5)*.1
    for a,b,s in intervals:
        keep=(t>=a)&(t<b)
        print(case,s,a,b,'median DC/RMS mV',np.median(mean[keep]),np.median(rms[keep]))


if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    render('4m1','启停记录',[(0,15,'STOP'),(25,45,'50 Hz'),(55,70,'STOP'),
                         (80,90,'50 Hz'),(100,115,'30 Hz')],[15,45,70,90,115])
    render('back4','通电全程停泵',[(0,np.inf,'STOP')],[])
