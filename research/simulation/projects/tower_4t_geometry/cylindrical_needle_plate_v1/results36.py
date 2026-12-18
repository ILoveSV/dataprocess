"""Run from repository root. Use saved samples unless --extract is given."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
base=Path(__file__).parent
figs=Path('thesis/论文终稿/figs')
h=Path('analysis/high_voltage_20261210')
mpl.rcParams.update({'font.family':['Times New Roman','SimSun'],'font.size':10,'pdf.fonttype':42,'axes.unicode_minus':False})
def save(fig,name):
    fig.savefig(figs/('hv36_'+name+'.pdf'),bbox_inches='tight',dpi=240)
    plt.close(fig)
if '--extract' in sys.argv:
    data={}
    for fname in ['Pulse36']:
        for line in open(base/(fname+'.out'),errors='replace'):
            a=line.strip().split(',')
            if a[0] not in ['RX','PLATE','MAP','GAS']:continue
            data.setdefault(a[0]+a[1],[]).append(list(map(float,a[2:])))
    np.savez_compressed(base/'fields36.npz',**data)
d=np.load(base/'fields36.npz')
K=6*np.pi*8.8541878128e-18
def field(a):
    return np.linalg.norm(a[...,4:],axis=-1)
def rx(k):
    return d['RX'+k][0,4:]
def q(k):
    return K*np.linalg.norm(rx(k))
rows=[]
for key in d.files:
    if key.startswith('RX'):
        k=key[2:]
        rows.append([k,d['PLATE'+k][0,0],*rx(k),q(k)])
tab=pd.DataFrame(rows,columns='case plate_real Ex Ey Ez ImEx ImEy ImEz C_per_V'.split())
tab.to_csv(base/'transfer36.csv',index=False,lineterminator="\n")
print(tab[['case','plate_real','C_per_V']])
if '--measure' in sys.argv:
    rows=[]
    for a in pd.read_csv(h/'records.csv').itertuples():
        air=a.setup=='air_candidate'
        z=np.load(h/'cache'/(str(a.tag)+'.npz'))
        keep=np.delete(np.arange(12),[int(j)-1 for j in a.excluded.split(';')])
        lo,hi=[z[key][:,keep].astype(float) for key in ['low','high']]
        baseline=np.median((lo[:1000]+hi[:1000])/2,axis=0)
        v=np.sort(np.maximum(abs(lo-baseline),abs(hi-baseline)),axis=1)[:,-3]
        win=[(3,7),(8,12)] if air else [(8,12),(23,29)]
        if pd.isna(a.kv):win=[(1,5),(1,5)]
        rows.append([a.tag,'H1' if air else 'H2',a.detector,a.kv,len(v),*[v[l*1000:u*1000].max() for l,u in win]])
    pd.DataFrame(rows,columns='tag group tc kv ms on off'.split()).to_csv(base/'peaks36.csv',index=False,lineterminator="\n")
peaks=pd.read_csv(base/'peaks36.csv')
ratio=q('WLF1')/q('ALF1')
print('ratio',ratio)
fig,axs=plt.subplots(1,2,figsize=(6.2,2.6),layout='constrained')
pred=[]
for tc,ax in zip(['TC1','TC2'],axs):
    a=peaks[peaks.tc==tc]
    bg=a[(a.group=='H1') & a.kv.isna()].on.median()
    x=a[(a.group=='H1') & a.kv.notna()]
    gain=(x.kv*(x.on-bg).clip(lower=0)).sum()/(x.kv**2).sum()
    print(tc,bg,gain)
    for group,color,mark in [('H1','#126797','o'),('H2','#bf5420','^')]:
        b=a[(a.group==group)&a.kv.notna()]
        u=np.array([1,b.kv.max()])
        g=gain*(1 if group=='H1' else ratio)
        ax.semilogy(b.kv,b.on,mark,ms=3.5,mfc='none',color=color,alpha=.7)
        ax.semilogy(u,bg+g*u,color=color,label=group+(' 标定' if group=='H1' else ' 预测'))
        for k,v in b.groupby('kv'):
            pred.append([tc,group,k,bg,g,bg+g*k,v.on.median(),v.on.max(),v.off.max()])
        print(group,'MAE',np.abs(b.on-bg-g*b.kv).mean(),'med',b.on.median(),'max',b.on.max(),b.off.max())
    ax.set(title=tc,xlabel='设定电压 / kV',ylabel='窗口峰值 / V',ylim=(1e-2,20))
    ax.grid(alpha=.2);ax.legend(fontsize=8)
save(fig,'compare')
pd.DataFrame(pred,columns='tc group kv bg slope predicted median maximum off_max'.split()).to_csv(base/'predict36.csv',index=False,lineterminator="\n")
for case in ['ALF1','WLF1']:
    f=field(d['GAS'+case]).reshape(101,201)
    print(case,f[50,[21,30,95,165]],np.nanmax(f))
for case,water in [('ALF1',False),('WLF1',True)]:
    fig,axs=plt.subplots(1,2,figsize=(6.25,2.45),layout='constrained')
    data=d['MAP'+case].reshape(101,181,10)
    z=np.linspace(-1.48 if water else -.64,1.52 if water else 2.36,101)
    y=np.linspace(-3.2,1.3,181)
    for ax,arr,name,norm in zip(axs,[data[:,:,3]*10,field(data)*1e4],['电位 / kV','场强 / (V/m)'],[LogNorm(.001,10),LogNorm(.01,1e5)]):
        im=ax.pcolormesh(y,z,np.maximum(arr,norm.vmin),norm=norm,cmap='viridis',rasterized=True)
        ax.plot(*d['RX'+case][0,1:3]*.001,'w+',ms=8)
        ax.set(xlabel='y / m',ylabel='z / m',title=name,aspect='equal')
        fig.colorbar(im,ax=ax,shrink=.7)
    save(fig,case)
fig,axs=plt.subplots(2,1,figsize=(6.1,3.5),layout='constrained')
for ax,k,title in zip(axs,['ALF1','WLF1'],['空气','水塔']):
    im=ax.pcolormesh(np.arange(-20,181),np.arange(-50,51),field(d['GAS'+k]).reshape(101,201)*10,norm=LogNorm(.01,30000),cmap='inferno',rasterized=True)
    ax.set(ylabel='横向 / mm',title=title+'环境')
    ax.axvline(0,color='white',lw=.6,ls='--')
axs[-1].set_xlabel('距针尖的轴向距离 / mm')
fig.colorbar(im,ax=axs,label='场强 / (kV/m)')
save(fig,'gap')
# Normalised RC charging, finite conductive interval, recovery and switch-off.
time=np.linspace(0,12,2401)
state=np.zeros_like(time)
for i,x in enumerate(time[:-1]):
    drive=float(1<=x<9)
    rate=1+99*(4<=x<4.05)
    state[i+1]=drive/rate+(state[i]-drive/rate)*np.exp(-rate*.005)
ref=np.where(time<1,0,1-np.exp(1-time))-np.where(time<9,0,1-np.exp(9-time))
fig,axs=plt.subplots(1,2,figsize=(6.3,2.45),layout='constrained')
traces=[time,ref,state]
for ax,k,title in zip(axs,['ALF1','WLF1'],['空气','水塔']):
    e=rx(k)
    change=e-rx('ASF1') if k=='ALF1' else e-rx('WSF1')
    print(k,'switch,bridge fC',K*1e19*np.linalg.norm(e),K*1e19*np.linalg.norm(change))
    for curve,label in [(ref[:,None]*e,'通断'),(ref[:,None]*e+(state-ref)[:,None]*change,'短时导通')]:
        vals=np.linalg.norm(curve,axis=1)*K*1e19
        traces.append(vals)
        ax.plot(time,vals,label=label,lw=1.25,ls='--' if label=='通断' else '-',alpha=.87)
    ax.set(title=title+'环境',xlabel='归一化时间',ylabel='电荷差模值 / fC')
    ax.legend(fontsize=8)
save(fig,'pulse')
np.savetxt(base/'pulse36.csv',np.array(traces).T,delimiter=',',header='tau,reference,gap,air_ref_fC,air_fC,tower_ref_fC,tower_fC')
