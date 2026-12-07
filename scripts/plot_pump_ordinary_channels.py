"""Compare archived pump features that do not use CH8."""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'analysis/lab_background_screen_20261119'
OUT=ROOT/'analysis/pump_onoff_evidence_20261126'


def main():
    data=pd.read_csv(SOURCE/'pump_windows.csv')
    data=data[(data.date==1112)&(data.start_s>=15)&data.usable].copy()
    data['coh_change_x1000']=data.coh_80000_199900*1000
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,axes=plt.subplots(2,3,figsize=(14,7),sharex=True,sharey='row',layout='constrained')
    for j,d in enumerate((2,3,4)):
        active=data[data.case==f'{d}m1']
        stop=data[data.case==f'back{d}']
        for i,(feature,title) in enumerate([('coh_change_x1000','80–199.9 kHz 相干变化 ×1000'),
                                            ('rms','宽带 RMS 相对参考 (dB)')]):
            ax=axes[i,j]
            for r in active.itertuples():
                if r.label0.startswith('RUN'):
                    ax.axvspan(r.start_s,r.start_s+5,color='#db9753',alpha=.15,lw=0)
            ax.plot(active.start_s+2.5,active[feature],'o-',lw=1.5,ms=3,color='#236d83',label='启停记录')
            ax.plot(stop.start_s+2.5,stop[feature],'.-',lw=1,ms=4,color='#6d6f72',label='全程停泵记录')
            ax.axhline(0,color='.6',lw=.65);ax.grid(alpha=.2)
            if i==0:ax.set_title(f'{d} m')
            if j==0:ax.set_ylabel(title)
            if i==1:ax.set_xlabel('各自采集开始后的时间 (s)')
    axes[0,0].legend(loc='best',fontsize=9)
    fig.suptitle('11.12 TC2 水泵｜普通通道特征，不使用 CH8\n每点 5 s；橙底为启停记录名义稳定运行窗，灰线为另一条全程停泵记录',fontsize=14)
    fig.savefig(OUT/'ordinary_features_vs_stop.png',dpi=155);plt.close(fig)


if __name__=='__main__':main()
