from pathlib import Path
import sys
import numpy as np
import pandas as pd
from scipy.stats import probplot
import matplotlib.pyplot as plt

out = Path(__file__).resolve().parent
cache = out.parent / 'battery_20261120' / 'cache'
rows = []
for p in sorted(cache.glob('*.npz')):
    with np.load(p) as z:
        mu = z['dc'][20:120].astype(float)*1000
        # Total variance = mean within-block variance + variance of block means.
        a = np.hypot(z['rms'][20:120],z['slow'][20:120]).astype(float)*1000
        for i in range(12):
            rows.append([p.stem,i+1,mu[:,i].mean(),np.sqrt(np.mean(a[:,i]**2)+mu[:,i].var()),a[:,i].std(ddof=1)])
df = pd.DataFrame(rows,columns=['record','channel','M_mV','A_mV','W_mV'])
df.to_csv(out/'ch8_battery_2to12s.csv', index=False)
bg=df[df.record.isin(['150341','150823'])]
print(bg.query('channel==8').to_string(index=False))
print(bg[~bg.channel.isin([8,11])].groupby('record').median(numeric_only=True))
print('s1', bg.query('channel==8').iloc[:,2:].std().to_dict())
h=pd.read_csv(out/'file_readings_mV.csv')
print(h.query('channel==8').groupby(['day','distance_m'])[['M','A','W']].median())
plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
channel = int(sys.argv[1]) if len(sys.argv) > 1 else 8
assert 1 <= channel <= 12
fig, axes = plt.subplots(2,4,figsize=(15,6),layout='constrained')
for axs,name,p in zip(axes,['纯背景','循环'],['150341','152806']):
    with np.load(cache/(p+'.npz')) as z:
        x=z['dc'][20:520,channel-1].astype(float)*1000
    axs[0].plot(2.05+.1*np.arange(len(x)),x,lw=1)
    axs[0].set(xlabel='文件内时间 (s)',ylabel=f'{name} | CH{channel} (mV)',title='顺序图',xlim=(2,52))
    axs[0].ticklabel_format(axis='y', style='plain', useOffset=False)
    axs[1].scatter(x[:-1],x[1:],s=4)
    axs[1].set(xlabel='上一窗 (mV)',ylabel='下一窗 (mV)',title='滞后图')
    axs[2].hist(x,bins=25)
    axs[2].set(xlabel='电压 (mV)',ylabel='窗数',title='直方图')
    (q,v),(b,c,_)=probplot(x)
    axs[3].scatter(q,v,s=4)
    axs[3].plot(q,c+b*q,color='#ab6420')
    axs[3].set(xlabel='理论正态分位数',ylabel='实测分位数 (mV)',title='正态概率图')
fig.suptitle(f'TC2 电池实验 | CH{channel} 每 0.1 s 均值 | 两条独立记录的 2–52 s，各面板独立坐标')
fig.savefig(out/f'ch{channel}_four.png',dpi=135)
