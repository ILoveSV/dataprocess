"""Summarize waveform coherence without conflating it with envelope agreement."""
from html import escape
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from tank_timed_search import OUT


def run():
    d=pd.read_csv(OUT/'raw_coherence_pairs.csv')
    per=d.groupby(['file','detector','medium','kv','lo_hz'])[['before','middle','after','change']].median().reset_index()
    per.to_csv(OUT/'raw_coherence_file_summary.csv',index=False,encoding='utf-8-sig')
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,'font.size':10})
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for ax,det in zip(axes,['TC1','TC2']):
        s=per[(per.detector==det)&(per.lo_hz==101900)]
        for r in s.itertuples():
            ax.plot([0,1,2],[r.before,r.middle,r.after],color='#888888' if r.medium=='control' else '#176b90' if r.kv==5 else '#bd6a30',alpha=.65,marker='o',ms=3)
        ax.set(title=det+'：101.9–102.7 kHz普通通道对中位相干性',xticks=[0,1,2],xticklabels=['1–3 s','6–8 s','末2 s'],ylabel='幅值平方相干性',ylim=(0,1));ax.grid(alpha=.2)
    fig.suptitle('原始波形相干性｜每段20个0.1 s窗；蓝5 kV、橙10 kV、灰4条历史背景；末段操作状态有不确定性')
    fig.savefig(OUT/'03_raw_coherence.png',dpi=145);plt.close(fig)
    html='<html lang="zh"><meta charset="utf-8"><title>水塔操作时序与阵列响应</title><style>body{font-family:Microsoft YaHei;max-width:1450px;margin:30px auto}img{max-width:100%}</style><h1>水塔操作时序与阵列响应</h1><a href="README.md">完整报告</a>'
    for p in sorted(OUT.glob('*.png')):html+=f'<h2>{escape(p.stem)}</h2><img src="{p.name}">'
    (OUT/'index.html').write_text(html+'</html>',encoding='utf8')
    print(per.groupby(['detector','medium','kv','lo_hz'])[['before','middle','after','change']].median().to_string())


if __name__=='__main__':run()
