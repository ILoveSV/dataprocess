"""Inspect repeatable TC1 low-voltage bands without assuming switch timing."""
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from tank_narrowband_extract import OUT


def main():
    inv=pd.read_csv(OUT/'split_manifest.csv')
    low=inv[(inv.detector=='TC1')&(inv.medium=='salt')&(inv.kv==10)]
    specs=[(4,102320),(5,102220),(8,198350)]
    rows=[]
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,'font.size':9})
    fig,axes=plt.subplots(2,3,figsize=(15,8),layout='constrained')
    for col,(ch,f) in enumerate(specs):
        for r in low.itertuples():
            with np.load(r.cache) as z:p=z['psd'][:,ch-1]
            t=np.arange(len(p))*.5+.25;k=f//10
            rms=np.sqrt(p[:,k-3:k+4].sum(1)*10)*1e6
            ref=np.median(rms[:2]);end=np.median(rms[-2:])
            axes[0,col].plot(t,rms,lw=1,ls='-' if r.split=='validation' else '--',label=r.file[8:14])
            axes[1,col].plot(t,20*np.log10(rms/ref),lw=1,ls='-' if r.split=='validation' else '--')
            rows.append(dict(file=r.file,ch=ch,frequency_hz=f,split=r.split,initial_rms_uv=ref,
                             maximum_rms_uv=rms.max(),final_rms_uv=end,
                             peak_time_s=t[rms.argmax()],max_change_db=20*np.log10(rms.max()/ref)))
        axes[0,col].set(title=f'TC1 CH{ch} / {f/1000:.2f} kHz / 盐水10 kV',ylabel='固定窄带 RMS (µV)')
        axes[1,col].set(ylabel='相对首秒幅值 (dB)',xlabel='采集开始时间 (s)，非加压对齐时间')
        axes[0,col].legend(fontsize=7,ncol=2)
        for ax in axes[:,col]:ax.grid(alpha=.2)
    fig.suptitle('低压重复候选｜每条线一个文件；实线留出、虚线发现；三个通道分别选频，并非共同外场频率')
    fig.savefig(OUT/'05_TC1_10kv_repeated_candidates.png',dpi=145);plt.close(fig)
    pd.DataFrame(rows).to_csv(OUT/'TC1_10kv_band_levels.csv',index=False,encoding='utf-8-sig')
    r=low[low.split=='validation'].iloc[0]
    with np.load(r.cache) as z:p=z['psd'][:,3]
    t=np.arange(len(p))*.5+.25;f=np.arange(20001)*10
    fig,axes=plt.subplots(2,1,figsize=(13,7),layout='constrained')
    mask=(f>=101500)&(f<=103900)
    db=10*np.log10(np.maximum(p[:,mask],1e-30))
    im=axes[0].pcolormesh(t,f[mask]/1000,db.T,shading='auto',vmin=-130,vmax=-85)
    fig.colorbar(im,ax=axes[0],label='PSD (dB re V²/Hz)')
    axes[0].axhline(102.32,color='white',ls='--',lw=.7)
    axes[0].set(ylabel='频率 (kHz)',xlabel='时间 (s)')
    for use,label in [(t<1,'首秒'),((t>=4)&(t<6),'4–6 s'),((t>=8)&(t<12),'8–12 s'),(t>t[-1]-1,'末秒')]:
        axes[1].plot(f[mask]/1000,10*np.log10(np.maximum(p[use][:,mask].mean(0),1e-30)),label=label)
    axes[1].set(xlabel='频率 (kHz)',ylabel='PSD (dB re V²/Hz)');axes[1].legend();axes[1].grid(alpha=.2)
    fig.suptitle(f'候选局部频谱结构｜{r.file} CH4｜时间区间用于描述，不是真实加压标签')
    fig.savefig(OUT/'06_TC1_candidate_spectrogram.png',dpi=145);plt.close(fig)
    print(pd.DataFrame(rows).groupby('ch')[['initial_rms_uv','maximum_rms_uv','final_rms_uv','max_change_db']].median().to_string())


if __name__=='__main__':main()
