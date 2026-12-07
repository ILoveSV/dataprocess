"""Raw CH5 shape and fixed-band held-date example for the November 12 3 m run."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile

from shape_plots import draw_row, plt
from narrowband_transfer_pump import ROOT, CASES, labels

SOURCE=ROOT/'analysis/pump_fullband_rms_20261126'
CACHE=ROOT/'experiments/20261112_pump/cache'
OUT=SOURCE/'ch5_example'
CH=5
CENTER=117497
WIDTH=311
CASE='3m1'


def band_trace(case,threshold):
    path=CACHE/case
    meta=json.loads((path/'metadata.json').read_text(encoding='utf8'))
    with np.load(path/'features.npz') as z:
        ix=np.flatnonzero(z['epoch_counts']==5)
        hz=slice(CENTER-WIDTH//2,CENTER+WIDTH//2+1)
        p=z['epoch_psd'][ix,CH-1,hz].sum(axis=1,dtype='float64')
    start=5*ix; cal=(start>=5)&(start<15)
    assert cal.sum()==2
    ref=np.median(p[cal]);delta=10*np.log10(p/ref)
    truth,intervals=labels(case,'20261112',start,meta['duration_s'],guard=0)
    truth[start<15]='CAL'
    score=np.isin(truth,['STOP','RUN30','RUN50'])
    pred=np.where(start<15,'CAL',np.where(delta<threshold,'RUN','STOP'))
    return pd.DataFrame(dict(case=case,start_s=start,end_s=start+5,mid_s=start+2.5,nominal=truth,
        rms_uv=np.sqrt(p)*1e6,delta_db=delta,baseline_uv=np.sqrt(ref)*1e6,threshold_db=threshold,
        threshold_uv=np.sqrt(ref*10**(threshold/10))*1e6,predicted=pred,scored=score,
        correct=score&(np.where(np.char.startswith(truth,'RUN'),'RUN','STOP')==pred))),meta,intervals


def shade(ax,intervals):
    cl={'STOP':'#9ba6a4','RUN50':'#d18b47','RUN30':'#8aaa63'}
    for a,b,s in intervals:ax.axvspan(a,b,color=cl[s],alpha=.16,lw=0,zorder=0)
    for t,_ in CASES[CASE][1]:ax.axvline(t,color='.44',ls='--',lw=.75)


def six_plot(meta,intervals):
    path=Path(meta['source']);n=40_000
    mean=[];rms=[]
    with TdmsFile.open(path) as f:
        g,=f.groups();ch=g.channels()[CH-1]
        assert ch.properties['NI_ChannelName']=='cDAQ9188-1B5105DMod2/ai0'
        assert len(ch)==meta['sample_count'] and np.isclose(ch.properties['wf_increment']*400_000,1)
        for start in range(0,len(ch)//n,100):
            x=ch[start*n:min(start+100,len(ch)//n)*n].reshape(-1,n)
            assert np.isfinite(x).all()
            mean.extend(x.mean(axis=1)*1000);rms.extend(x.std(axis=1)*1000)
    fig,axs=plt.subplots(1,6,figsize=(20,4.5),layout='constrained')
    draw_row(axs,np.asarray(mean),np.asarray(rms),'CH5','#26788a')
    for a in (axs[0],axs[-1]):
        a.set_xlim(0,meta['duration_s']);shade(a,intervals)
    fig.suptitle('11.12 水泵 · TC2 CH5 (Mod2/ai0) · 3 m',fontsize=16)
    fig.supxlabel(f'{path.name} ｜ {len(mean)} 个完整 0.1 秒窗，自动缩放、保留极端点 ｜ 着色为名义稳定段',fontsize=10)
    fig.savefig(OUT/'ch5_six_panel.png',dpi=155);plt.close(fig)


def band_plot(d,b,meta,intervals):
    fig,axs=plt.subplots(3,1,figsize=(12,8),sharex=True,height_ratios=[2.1,2.1,1.3],layout='constrained')
    for a in axs:
        shade(a,intervals);a.axvspan(5,15,facecolor='none',edgecolor='.5',hatch='///',lw=0)
        a.set_xlim(0,meta['duration_s'])
    a,c,e=axs
    a.plot(d.mid_s,d.rms_uv,'o-',ms=4,color='#24768a',label='3 m 启停记录')
    a.axhline(d.baseline_uv.iloc[0],ls=':',color='.3',label='本文件 5–15 s 停泵参考')
    a.set_ylabel('带内 RMS (µV)');a.legend(loc='upper right')
    c.plot(b.mid_s,b.delta_db,'o-',lw=1.1,ms=3,color='#858585',label='3 m 全程停泵，按其自身参考')
    c.plot(d.mid_s,d.delta_db,'o-',lw=1.5,ms=4,color='#24768a',label='启停记录，按其自身参考')
    c.axhline(d.threshold_db.iloc[0],ls='--',color='#a85033',label='训练日锁定阈值；低于它判 RUN')
    c.set_ylabel('相对参考 (dB)');c.legend(loc='best',ncol=2,fontsize=8)
    for s,g in d[d.scored].groupby('nominal'):
        e.scatter(g.mid_s,np.full(len(g),1),marker='s',s=30,color='#9d9f9f' if s=='STOP' else '#b77f49',zorder=3)
    for p,g in d[d.scored].groupby('predicted'):
        e.scatter(g.mid_s,np.zeros(len(g)),marker='s',s=30,color='#9d9f9f' if p=='STOP' else '#26788a',zorder=3)
    err=d[d.scored & ~d.correct]
    e.scatter(err.mid_s,np.zeros(len(err)),facecolor='none',edgecolor='#b14231',s=130,lw=1.6,zorder=4,label='误判')
    e.set(yticks=[0,1],yticklabels=['单带判定','名义工况'],ylim=(-.48,1.48),xlabel='各自采集开始后的时间 (s)')
    e.legend(loc='lower right',fontsize=8)
    for at,text in [(25,'开泵指令'),(50,'降至 30 Hz'),(90,'升至 50 Hz')]:
        a.text(at+.8,.97,text,transform=a.get_xaxis_transform(),ha='left',va='top',fontsize=9)
    for ax in axs:ax.grid(axis='x',alpha=.2)
    fig.suptitle('CH5 的 117.497 kHz 邻域（311 Hz 积分）与水泵计划状态\n'
                 '每点 5 秒，画在窗口中心；实际判定在窗末可用。灰底停泵，橙/绿底运行，斜线为校准',fontsize=14)
    fig.savefig(OUT/'ch5_rms_vs_pump_schedule.png',dpi=155);plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    rows=pd.read_csv(SOURCE/'pump_training_candidates.csv')
    row,=rows[(rows['mode']=='signed')&(rows.ch==CH)&(rows.hz==CENTER)&(rows.width==WIDTH)].itertuples()
    assert row.training_db<0
    d,meta,iv=band_trace(CASE,row.threshold_db);b,_,_=band_trace('back3',row.threshold_db)
    pd.concat([d,b]).to_csv(OUT/'window_trace.csv',index=False,encoding='utf-8-sig')
    six_plot(meta,iv);band_plot(d,b,meta,iv)
    print('Baseline and threshold RMS (uV):',d.baseline_uv.iloc[0],d.threshold_uv.iloc[0])
    print(d[d.scored].groupby('nominal').agg(n=('correct','size'),correct=('correct','sum'),rms_uv=('rms_uv','median'),db=('delta_db','median')))
    print(d[d.scored&~d.correct][['start_s','end_s','rms_uv','delta_db','nominal','predicted']].to_string(index=False))
    print('Dedicated STOP correctly held:', b.correct.sum(), '/', b.scored.sum())


if __name__=='__main__':main()
