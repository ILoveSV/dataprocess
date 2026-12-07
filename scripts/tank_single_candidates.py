"""Full-duration single-channel excursions, including previously hidden late events."""
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from tank_narrowband_extract import OUT


def main():
    inv=pd.read_csv(OUT/'records.csv');rows=[];saved={}
    for r in inv.itertuples():
        with np.load(r.cache) as z:m=z['mean'];v=np.sqrt(z['variance'])
        t=np.arange(len(m))*.1+.05
        ref=np.median(m[:10],axis=0)
        for ch in range(12):
            d=m[:,ch]-ref[ch];j=10+np.argmax(abs(d[10:]))
            rows.append(dict(file=r.file,group=r.group,detector=r.detector,medium=r.medium,kv=r.kv,ch=ch+1,
                             ordinary=str(ch+1) in r.channels.split(';'),baseline_v=ref[ch],
                             max_shift_v=d[j],time_s=t[j],max_rms_v=v[10:,ch].max(),
                             duration_over_10mv_s=np.sum(abs(d[10:])>.01)*.1))
        if r.medium=='salt' and r.kv in (5,10):saved[r.file]=(t,m-ref)
    df=pd.DataFrame(rows);df.to_csv(OUT/'full_duration_single_channels.csv',index=False,encoding='utf-8-sig')
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,axes=plt.subplots(2,2,figsize=(14,8),layout='constrained')
    for row,(det,ch) in enumerate([('TC1',4),('TC2',8)]):
        for col,kv in enumerate((5,10)):
            ax=axes[row,col]
            for r in inv[(inv.detector==det)&(inv.medium=='salt')&(inv.kv==kv)].itertuples():
                t,d=saved[r.file];ax.plot(t,d[:,ch-1],lw=.9,label=r.file[8:14])
            ax.set(title=f'{det} CH{ch} / {kv} kV',xlabel='采集时间 (s)，不对齐突变',ylabel='0.1 s均值相对首秒 (V)')
            ax.legend(ncol=3,fontsize=7);ax.grid(alpha=.2)
    fig.suptitle('单路大幅变化必须单列｜TC1 CH4与TC2 CH8；不是多道共同检出，也尚未判定硬件故障')
    fig.savefig(OUT/'04_single_channel_events.png',dpi=145);plt.close(fig)
    sub=df[(df.medium=='salt')&df.kv.isin([5,10])]
    print(sub.groupby(['detector','kv','ch']).agg(files=('file','size'),over_10mv=('duration_over_10mv_s',lambda v:int((v>0).sum())),max_shift_v=('max_shift_v',lambda v:float(abs(v).max()))).query('over_10mv>0').to_string())
    for det,ch in [('TC1',4),('TC2',8)]:
        a=df[(df.detector==det)&(df.ch==ch)&(df.medium=='control')]
        print('CONTROL',det,ch,len(a),abs(a.max_shift_v).max())


if __name__=='__main__':main()
