"""Summarize independently measured SJQ drift, phase grid and pulse proxies."""
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from sjq_signal_audit import ROOT, OUT


def main():
    files = pd.read_csv(OUT/'files.csv')
    channels = pd.read_csv(OUT/'channels.csv')
    pulse = pd.read_csv(OUT/'pulse_50ms.csv')
    hours = files.file.str.slice(8,14)
    ref = channels[channels.file==files.file.iloc[0]].set_index('ch').f0_hz
    historical = pd.read_csv(ROOT/'analysis/background_period_inventory/per_record_fundamentals.csv')
    rows=[]
    for (detector,family,key),g in historical[historical.verified].groupby(['detector','family','key']):
        ratio=(ref/g.set_index('ch').frequency_hz).dropna()
        scale=ratio.median()
        rows.append(dict(detector=detector,family=family,key=key,common_scale=scale,
                         n_ch=len(ratio),median_residual_pct=100*np.median(abs(ratio/scale-1))))
    pd.DataFrame(rows).to_csv(OUT/'historical_fingerprint.csv',index=False,encoding='utf-8-sig')
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,axes=plt.subplots(2,1,figsize=(11,7),layout='constrained')
    for i,r in enumerate(files.itertuples()):
        p=pulse[pulse.file==r.file]
        with np.load(OUT/(Path(r.file).stem+'.npz')) as z:
            e=z['phase_events'][:,0]
            m=z['metrics'][:,4]
        center=max(range(100),key=lambda k:np.sum(abs((e-k+50)%100-50)<=4))
        grid=abs((e-center+50)%100-50)
        files.loc[i,'grid_within_4ms_count']=np.sum(grid<=4)
        files.loc[i,'max_grid_deviation_ms']=grid.max(initial=0)
        files.loc[i,'usable_pulse_windows']=len(p)
        files.loc[i,'residual_peaks_per_50ms']=p.events.median()
        files.loc[i,'period_matches_per_50ms']=p.same_sign_period_matches.median()
        files.loc[i,'period_phase_fraction']=p.phase_fraction.median()
        if i==4:
            predicted=abs(400000-74*m[:,2]); time=.05+.1*np.arange(len(m))
            keep=m[:,4]*1e6>=20
            files.loc[i,'strong_4k_windows_ge20uv']=keep.sum()
            files.loc[i,'strong_4k_fold_error_median_hz']=np.median(abs(m[keep,3]-predicted[keep]))
            axes[1].plot(time,predicted,label='第74阶折叠预测',color='#236e83',alpha=.75)
            axes[1].scatter(time[keep],m[keep,3],s=11,color='#a14e30',label='局部峰 ≥20 µV RMS')
            axes[1].axhline(4000,color='.4',ls=':',label='恰好4000 Hz')
    axes[0].plot(hours,files.residual_peaks_per_50ms,'o-',label='所有越限残差峰',color='#236e83')
    axes[0].plot(hours,files.period_matches_per_50ms,'s-',label='间隔100±1点的同号峰对',color='#a14e30')
    axes[0].set(ylabel='每50 ms中位数',xlabel='文件时刻 HHMMSS',title='公共残差：第二份300 V开始换了背景状态')
    axes[1].set(ylim=(3900,4080),ylabel='频率 (Hz)',xlabel='记录内时间 (s)',
                title='第二份300 V：Mod2/ai0的强局部谱峰跟踪自身折叠谐波')
    for ax in axes:ax.legend();ax.grid(alpha=.2)
    fig.savefig(OUT/'pulse_vs_alias.png',dpi=145);plt.close(fig)
    files.to_csv(OUT/'cross_checks.csv',index=False,encoding='utf-8-sig')
    keep=['condition','phase_events','grid_within_4ms_count','max_grid_deviation_ms','usable_pulse_windows',
          'period_matches_per_50ms','strong_4k_windows_ge20uv','strong_4k_fold_error_median_hz']
    print(files[keep].to_string(index=False))


if __name__=='__main__':main()
