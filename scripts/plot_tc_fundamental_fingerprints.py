"""Visual comparison of historical same-number TC1 and TC2 fundamentals."""
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd

from channel_frequency_fingerprint import ROOT, pool, reference

OUT=ROOT/'analysis/device_frequency_specificity_20261125'


def main():
    d=pool().query("cohort in ['TC1', 'TC2']").copy()
    common=[ch for ch in range(1,13) if ch!=8]
    d['aligned_hz']=np.nan
    for tc,g in d.groupby('detector'):
        ref=reference(g).loc[common]
        for _,r in g.groupby('record'):
            q=r.set_index('ch').hz
            scale=(q/ref).dropna().median()
            d.loc[r.index,'aligned_hz']=r.hz/scale
    d.loc[(d.detector=='TC2') & (d.ch==8),'aligned_hz']=np.nan
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,'font.size':11})
    fig,axes=plt.subplots(2,1,figsize=(12,8),sharex=True,layout='constrained')
    stats=[]
    palette={'TC1':'#20738c','TC2':'#b85e31'}
    for ax,col in zip(axes,['hz','aligned_hz']):
        for tc,offset in [('TC1',-.11),('TC2',.11)]:
            g=d[d.detector==tc].dropna(subset=[col]);color=palette[tc]
            day=g.groupby(['day','ch'])[col].median().reset_index()
            summary=g.groupby('ch')[col].agg(['min','max','size'])
            summary['median']=day.groupby('ch')[col].median()
            for ch,row in summary.iterrows():
                days=day[day.ch==ch][col]/1000
                xx=ch+offset
                ax.vlines(xx,row['min']/1000,row['max']/1000,color=color,lw=2,alpha=.36)
                ax.scatter(xx+np.linspace(-.035,.035,len(days)),days,s=12,color=color,alpha=.5,zorder=3)
                stats.append(dict(scale=col,detector=tc,ch=ch,records=int(row['size']),days=len(days),
                                  min_hz=row['min'],max_hz=row['max'],date_equal_median_hz=row['median']))
            line=summary['median'].reindex(range(1,13))/1000
            if tc=='TC2':line.loc[8]=np.nan
            ax.plot(np.arange(1,13)+offset,line,'o-',color=color,lw=1.9,ms=6,zorder=4)
            if tc=='TC2' and col=='hz':
                ax.scatter(8+offset,summary.loc[8,'median']/1000,s=40,facecolor='white',edgecolor=color,zorder=4)
                ax.annotate('CH8：仅 6 条有确认基频',xy=(8.11,5.63),xytext=(8.4,5.05),fontsize=9,
                            arrowprops={'arrowstyle':'-','color':color},color=color)
        ax.set(xticks=range(1,13),xlim=(.6,12.4));ax.grid(axis='y',alpha=.22)
    axes[0].set(title='A. 原始基频：同号通道并排比较',ylabel='实测基频 (kHz)')
    axes[1].set(title='B. 对每条记录校正共同倍率：比较通道排列，不比较整体频率高低',
                ylabel='统一至约 7 kHz 标度 (kHz)',xlabel='采集通道编号')
    handles=[Line2D([0],[0],color=c,marker='o',label=t) for t,c in palette.items()]
    axes[0].legend(handles=handles,ncol=2,loc='upper right')
    fig.suptitle('TC1 与 TC2 的通道基频指纹\nTC1 51 条、TC2 后期 72 条；不混入 TC2 5.12 或 SJQ',fontsize=15)
    fig.supxlabel('细竖线：全部有效记录范围    小点：各日中位数    大点：各日中位数再取中位',fontsize=10)
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT/'tc_fingerprint_comparison.png',dpi=155);plt.close(fig)
    out=pd.DataFrame(stats)
    out.to_csv(OUT/'tc_fingerprint_comparison.csv',index=False,encoding='utf-8-sig')
    print(out.pivot(index='ch',columns=['scale','detector'],values='date_equal_median_hz').round(1).to_string())


if __name__=='__main__':main()
