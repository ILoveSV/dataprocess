"""Plots and descriptive checks for the transparent-tank narrowband study."""
from html import escape
import json
import numpy as np
import pandas as pd
from scipy import ndimage
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from tank_narrowband_extract import OUT
from narrowband_transfer_drift import follow_ridge


def main():
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,'font.size':9})
    inv=pd.read_csv(OUT/'split_manifest.csv')
    cand=pd.read_csv(OUT/'candidates.csv')
    summary=pd.read_csv(OUT/'candidate_summary.csv')
    fig,axes=plt.subplots(2,2,figsize=(13,8),layout='constrained')
    for ax,(det,med) in zip(axes.flat,[(d,m) for d in ('TC1','TC2') for m in ('fresh','salt')]):
        sub=summary[(summary.detector==det)&(summary.medium==med)&(summary['rank']==1)]
        for j,family in enumerate(('fixed','tracked')):
            for offset,role,color in [(-.17,'target_validation','#176b90'),(.17,'control_validation','#9a9a9a')]:
                r=sub[(sub.family==family)&(sub.role==role)].iloc[0]
                value=r.exceeds/r.records
                ax.bar(j+offset,value,.3,color=color,label='低压留出' if offset<0 else '背景留出')
                ax.text(j+offset,value+.025,f'{r.exceeds}/{r.records}',ha='center')
        ax.set(title=f'{det} / {med}',xticks=[0,1],xticklabels=['固定窄带第一候选','跟踪自身谐波第一候选'],ylim=(0,1.15),ylabel='超过训练背景上限的文件比例')
        ax.grid(axis='y',alpha=.2)
    axes[0,0].legend(handles=axes[0,0].get_legend_handles_labels()[0][:2],labels=['低压留出','背景留出'])
    fig.suptitle('前半重复选频，后半重复核对｜文件级候选越限，不是通断识别准确率')
    fig.savefig(OUT/'01_held_repeats.png',dpi=145);plt.close(fig)
    for det in ('TC1','TC2'):
        fig,axes=plt.subplots(3,2,figsize=(14,10),layout='constrained')
        for col,med in enumerate(('fresh','salt')):
            selected=cand[(cand.detector==det)&(cand.medium==med)&(cand.family=='fixed')&(cand['rank']==1)].iloc[0]
            ch=int(selected.ch)-1;k=int(selected['index'])
            low=inv[(inv.detector==det)&(inv.medium==med)&inv.kv.isin([5,10])]
            for r in low.itertuples():
                with np.load(r.cache) as z:p=z['psd'][:,ch]
                t=np.arange(len(p))*.5+.25
                fixed=p[:,k-3:k+4].sum(1)*10
                freq,tracked=follow_ridge(p,k)
                color='#176b90' if r.kv==5 else '#c06b2c'
                style='-' if r.split=='validation' else '--'
                axes[0,col].plot(t,10*np.log10(fixed/np.median(fixed[:2])),color=color,ls=style,lw=.8,alpha=.65)
                axes[1,col].plot(t,10*np.log10(tracked/np.median(tracked[:2])),color=color,ls=style,lw=.8,alpha=.65)
                axes[2,col].plot(t,freq-freq[0],color=color,ls=style,lw=.8,alpha=.65)
            axes[0,col].set(title=f'{med} / CH{ch+1} / 固定 {k*10/1000:.2f} kHz',ylabel='固定带相对首秒 (dB)')
            axes[1,col].set(ylabel='跟踪峰相对首秒 (dB)')
            axes[2,col].set(ylabel='跟踪峰频移 (Hz)',xlabel='采集开始后的时间 (s)，未对齐加压')
            for ax in axes[:,col]:ax.grid(alpha=.2)
        fig.suptitle(f'{det} 固定带与局部峰搜索｜弱峰搜索可能失锁，不能直接当成真实频漂｜蓝5 kV、橙10 kV；实线留出')
        fig.savefig(OUT/f'02_{det}_ridge_audit.png',dpi=145);plt.close(fig)
    channels=pd.read_csv(OUT/'channel_features.csv').merge(inv[['file','split','group']],on='file')
    scored=[]
    metrics=['mean_excursion_uv','rms_excursion_db','fundamental_span_hz','mean_step_uv','native_amplitude_excursion_db']
    for det in ('TC1','TC2'):
        part=channels[(channels.detector==det)&channels.ordinary]
        cal=part[(part.medium=='control')&(part.split=='discovery')]
        thresholds=cal.groupby('ch')[metrics].max()
        for file,g in part.groupby('file'):
            available=g[g.ch.isin(thresholds.index)]
            for metric in metrics:
                ratio=available[metric].to_numpy()/np.maximum(thresholds.loc[available.ch,metric].to_numpy(),1e-12)
                scored.append(dict(file=file,detector=det,medium=g.medium.iloc[0],kv=g.kv.iloc[0],split=g.split.iloc[0],
                                   metric=metric,channels_over=int((ratio>1).sum()),max_ratio=float(ratio.max()),
                                   third_ratio=float(np.sort(ratio)[-3]) if len(ratio)>=3 else np.nan))
    scored=pd.DataFrame(scored)
    scored.to_csv(OUT/'multichannel_scores.csv',index=False,encoding='utf-8-sig')
    agg=scored.assign(three_over=scored.channels_over>=3).groupby(['detector','medium','kv','split','metric']).agg(
        files=('file','size'),three_over=('three_over','sum'),median_max_ratio=('max_ratio','median')).reset_index()
    agg.to_csv(OUT/'multichannel_summary.csv',index=False,encoding='utf-8-sig')
    fig,axes=plt.subplots(2,3,figsize=(15,8),layout='constrained')
    for row,det in enumerate(('TC1','TC2')):
        for col,(metric,name) in enumerate(zip(metrics[:3],['0.1 s均值偏离','0.1 s RMS变化','自身基频漂移'])):
            ax=axes[row,col]
            s=scored[(scored.detector==det)&(scored.metric==metric)]
            groups=[s[(s.medium=='control')&(s.split=='validation')],s[(s.medium=='fresh')&s.kv.isin([5,10])],s[(s.medium=='salt')&s.kv.isin([5,10])],s[s.kv>=15]]
            for j,g in enumerate(groups):
                ax.scatter(j+np.linspace(-.12,.12,len(g)),g.third_ratio,s=18,color=['#777777','#176b90','#1b8c68','#c06b2c'][j])
            ax.axhline(1,color='.4',ls='--');ax.set_yscale('symlog',linthresh=1)
            ax.set(title=f'{det} / {name}',xticks=range(4),xticklabels=['留出背景','淡水低压','盐水低压','高压'],ylabel='第三大通道 / 各通道背景上限')
            ax.grid(alpha=.2)
    fig.suptitle('多通道共同变化｜每点一条文件；超过1代表至少三路超出各自历史训练背景上限')
    fig.savefig(OUT/'03_multichannel_checks.png',dpi=145);plt.close(fig)
    html='<html lang="zh"><meta charset="utf-8"><title>透明器件低压候选复核</title><style>body{max-width:1400px;margin:25px auto;font-family:Microsoft YaHei}img{width:100%}</style><h1>透明器件：TC1 / TC2 低压候选复核</h1><p><a href="README.md">完整说明</a></p>'
    for p in sorted(OUT.glob('*.png')):html+=f'<h2>{escape(p.stem)}</h2><img src="{p.name}">'
    (OUT/'index.html').write_text(html+'</html>',encoding='utf-8')
    print(agg[(agg.split=='validation')].to_string(index=False),flush=True)


if __name__=='__main__':main()
