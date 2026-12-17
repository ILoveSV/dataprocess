"""Run in this directory after FieldMaps.java, or from archived samples."""
import numpy as np
from pathlib import Path
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle,Ellipse
from matplotlib.colors import BoundaryNorm
mpl.rcParams.update({'font.family':['Times New Roman','SimSun'],'font.size':10,'pdf.fonttype':42,'axes.linewidth':.6})
out=Path('../../../../thesis/论文终稿/figs')
def save(fig,name):
    fig.savefig(out/('sub_'+name+'.pdf'),bbox_inches='tight',pad_inches=.04,dpi=300)
    plt.close(fig)
p=Path('field_samples.npz')
if Path('mapsout.log').exists():
    data={}; grids={};checks=[]
    for line in open('mapsout.log',encoding='utf8',errors='ignore'):
        if line.startswith(('WET,','AIR,')):
            key,id,i,row=line.split(',',3)
            a=data.setdefault(key+id,[])
            assert int(i)==len(a)
            a.append([float(v) for v in row.split(',')])
        if line.startswith('HASH,'):
            _,id,g=line.split(',',2);grids[id]=g.strip()
        if line.startswith(('HASH,','CHECK,')):checks.append(line)
    for ids in [('0','5','10','20'),('ref','midlow','midhigh','low','high','swirl')]:
        assert len({grids[i] for i in ids})==1
    Path('field_audit.csv').write_text(''.join(checks))
    np.savez_compressed(p,**{k:np.array(v).reshape(101,161,-1) for k,v in data.items()})
d=np.load(p)
x=np.arange(-100,61)
K=6*np.pi*8.8541878128e-18
def norm(a):return np.linalg.norm(a[...,1:4],axis=-1)
def delta(k,i):
    f=lambda s:d[k+s]
    if i=='shaft':return (f('high')-f('low')+np.sqrt(2)*(f('midhigh')-f('midlow')))/4
    if i=='wake':return f('swirl')-f('ref')
    return f(i)-f('0')
fig,axs=plt.subplots(2,1,figsize=(7.1,3.35),layout='constrained')
for j,ax in enumerate(axs):
    ax.set_aspect('equal')
    ax.set(xlim=(-31,31),ylim=(-5,8),ylabel=('z + 20 / m','y / m')[j])
    ax.add_patch(Ellipse((0,0),50,6,fc='#cadde8',ec='#32516b'))
    for l,b,w,h in [(-26,-.2,2,.4),(-26.2,-1.1,.2,2.2),(-24,-3,4,6),(-3,-.6 if j else 2.2,6,1.2 if j else 4)]:
        ax.add_patch(Rectangle((l,b),w,h,fc='#7494a7',ec='#24455b',lw=.7))
    if j:
        for xx in [-12,12]:
            for s in [-1,1]:
                ax.add_patch(Rectangle((xx-.75,s*2),1.5,s*1.15,fc='#555'))
                ax.plot(xx,s*3.19,'o',ms=4,color='#b9441b')
        ax.text(0,5,'辅助阳极',ha='center')
        for xx in [-12,12]:ax.plot([np.sign(xx)*4,xx],[5.6,3.6],color='k',lw=.6)
        ax.set_xlabel('x / m')
    else:
        for xx,t in [(-26,'桨盘'),(-21,'尾舵'),(7,'围壳'),(24,'艏部')]:
            ax.text(xx,5,t,ha='center')
save(fig,'geometry')
fig,axes=plt.subplots(3,1,figsize=(7,5.6),layout='constrained',sharex=True)
for j,(id,units,scale) in enumerate([('10','mV',1e3),('shaft','μV',1e6),('wake','μV',1e6)]):
    w=delta('WET',id);a=delta('AIR',id)
    b=norm(a)*K
    fig2,axs=plt.subplots(2,2,figsize=(7.4,4.55),layout='constrained')
    for i,(ax,z,t) in enumerate(zip(axs.flat,[w[:,:,0]*scale,norm(w)*scale,a[:,:,0]*scale,norm(a)*scale],['海水电位','海水电场模','空气电位','空气电场模'])):
        y=np.linspace(-50,0 if i<2 else 50,101)
        ax.set_facecolor('#474747')
        vmax=np.nanmax(abs(z))
        cm='viridis' if i%2 else 'RdBu_r'
        # Uneven contours retain low-amplitude outer features.
        levels=vmax*np.linspace(0,1,17)**2
        if i%2==0:levels=np.r_[-levels[:0:-1],levels]
        im=ax.contourf(x,y,z,levels=levels,cmap=cm,norm=BoundaryNorm(levels,256),corner_mask=False)
        for c in getattr(im,'collections',[]):c.set_rasterized(True)
        if i>=2:ax.axhline(20,ls='--',lw=.8,color='black' if i==2 else 'white')
        ax.set(xticks=[-100,-60,-20,20,60],ylabel=('z' if i<2 else 'y')+' / m',xlabel='x / m')
        ax.set_title('('+ 'abcd'[i]+') '+t+' / '+units+('/m' if i%2 else ''),fontsize=10)
        fig2.colorbar(im,ax=ax,ticks=levels[::len(levels)//4],format='%.2g',fraction=.05,pad=.025)
    save(fig2,id)
    ax=axes[j]
    factor=[1e20,1e22,1e24][j]
    for ii in (['5','10','20'] if j==0 else [id]):
        v=norm(delta('AIR',ii))[70,::2]*K
        print(ii,x[::2][v.argmax()],v.max(),v[50], 'surface min/max',np.nanmin(delta('WET',ii)[-1,:,0]),np.nanmax(delta('WET',ii)[-1,:,0]))
        ax.plot(x[::2],v*factor,label=ii+' A',lw=1.4)
    if not j:ax.legend(ncol=3,frameon=False)
    ax.set_ylabel(['保护电流 / 10⁻²⁰ C','轴系基波 / 10⁻²² C','运动感应 / 10⁻²⁴ C'][j])
    ax.grid(alpha=.22);ax.set_ylim(bottom=0);ax.set_xlim(-100,60)
axes[-1].set_xlabel('x / m')
save(fig,'lines')
import csv
phase=['high','midhigh','ref','midlow','low','midlow','ref','midhigh','high']
r=list(csv.DictReader(open('paired_circuit.csv')))
amps={row['case']:-float(row['Iprop_A']) for row in r}
fig,axs=plt.subplots(1,2,figsize=(7.1,2.25),layout='constrained')
for ax,y,t in zip(axs,[[amps[i] for i in phase],[d['AIR'+i][70,72,3]*1e6 for i in phase]],['桨盘回流 / A','垂向电场 / (μV/m)']):
    ax.plot(np.arange(9)*45,y,'o-',ms=4);ax.grid(alpha=.22);ax.set(xticks=np.arange(5)*90,xlabel='转角 / °',ylabel=t)
save(fig,'phase')
fig,axs=plt.subplots(1,2,figsize=(7.1,2.3),layout='constrained')
u=d['WETswirl'][40:81,30:75,4:]
for ax,i,t in zip(axs,[0,1],['轴向速度','横向速度']):
    m=ax.contourf(x[30:75],np.linspace(-30,-10,41),u[:,:,i],np.linspace(-1,1,21),cmap='RdBu_r',extend='both')
    ax.set(xlabel='x / m',ylabel='z / m',title=t+' / (m/s)')
fig.colorbar(m,ax=axs,ticks=[-1,-.5,0,.5,1])
save(fig,'flow')
h={}
for row in csv.DictReader(open('paired_heights.csv')):
    h.setdefault(row['case'],[]).append([float(row[k]) for k in ('bx_C','by_C','bz_C')])
for arr in [sum(np.array(h[i])*np.cos(j*np.pi/4)/4 for j,i in enumerate(phase[:-1])),np.subtract(h['swirl'],h['ref'])]:
    print(np.linalg.norm(arr,axis=1))
