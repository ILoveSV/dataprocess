"""Run after Pump180, PumpCuts and RollViews or with the archived pump_samples.npz."""
import numpy as np
from pathlib import Path
import sys
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
from matplotlib.patches import Circle
mpl.rcParams.update({'font.family':['Times New Roman','SimSun'],'font.size':10,'pdf.fonttype':42,'axes.linewidth':.6,'axes.unicode_minus':False})
dst=Path('../../../../thesis/论文终稿/figs')
if '--parse' in sys.argv:
    a={};audit=[]
    for name in ['Pump180Runout','Hydraulic','PumpCutsRunout','PipeMotionRunout']:
        for l in open(name+'.log',encoding='utf8',errors='ignore'):
            if l.startswith(('DONE,','PIPE,','PARAM,')):audit.append(l)
            if l.startswith('SAMPLE,'):
                _,k,i,row=l.split(',',3);t=a.setdefault(k,[]);assert len(t)==int(i);t.append(list(map(float,row.split(','))))
    assert len(a)==26 and all(np.isfinite(v).all() for v in a.values())
    np.savez_compressed('pump_samples.npz',**a)
    Path('pump_checks.txt').write_text(''.join(audit))
a=dict(np.load('pump_samples.npz'))
K=6*np.pi*8.8541878128e-18
def mag(v):return np.linalg.norm(v[...,1:4],axis=-1)
def save(fig,n):
    fig.savefig(dst/('pump180_'+n+'.pdf'),bbox_inches='tight',pad_inches=.04,dpi=300)
    plt.close(fig)
def panel(ax,x,y,z,title,labels,limits=None,div=False):
    opt={}
    if limits:opt['norm']=LogNorm(*limits)
    elif div:
        v=np.max(np.abs(z));opt.update(vmin=-v,vmax=v)
    m=ax.pcolormesh(x,y,z,shading='nearest',rasterized=True,cmap='RdBu_r' if div else 'viridis',**opt)
    ax.set(xlabel=labels[0],ylabel=labels[1]);ax.set_title(title,fontsize=10)
    ax.figure.colorbar(m,ax=ax,fraction=.048,pad=.025)
def room(ax,k,title,lim):
    v=a['10B'+str(k)][81:].reshape(101,121,-1)
    panel(ax,np.linspace(-1.5,2.7,121),np.linspace(-4.5,1,101),mag(v),title,['x / m','y / m'],lim)
    ax.add_patch(Circle((0,0),.28,fill=False,ec='white',lw=.9))
    for l,r in [(-1.5,-.45),(.45,2.7)]:ax.plot([l,r],[-1.78]*2,'w-',lw=1.4)
    ax.plot([0]*3,[-2.28,-3.28,-4.28],'wo',mec='k',ms=4)
    ax.set_aspect('equal')
fig,axs=plt.subplots(1,2,figsize=(7.1,2.72),layout='constrained')
v=a['section50'].reshape(151,151,-1)
s=np.linspace(-30,30,151)
for j,ax in enumerate(axs):
    panel(ax,s,s,v[:,:,0] if not j else mag(v[:,:,1:])/1000,['电位相量实部 / V','电场有效值 / (kV/m)'][j],['y / mm','(z − 0.40 m) / mm'],(.1,200) if j else None,not j)
    for l,x,y in [('A',-4,-2),('B',4,-2),('C',0,5),('PE',0,-9)]:
        ax.add_patch(Circle((x,y),3,fc='white',ec='k',lw=.5));ax.text(x,y,l,fontsize=7,ha='center',va='center')
    ax.set_aspect('equal')
save(fig,'section')
fig,axs=plt.subplots(1,2,figsize=(6.8,3.56),layout='constrained')
for ax,k in zip(axs,[30,50]):room(ax,k,str(k)+' Hz 电场有效值 / (V/m)',(.001,10))
save(fig,'drive')
fig,axs=plt.subplots(1,3,figsize=(7.6,2.96),layout='constrained')
for ax,k in zip(axs,[4,8,12]):room(ax,k*1000,str(k)+' kHz',(.0001,.1))
save(fig,'carrier')
fig,axs=plt.subplots(4,2,figsize=(7.4,7.65),layout='constrained')
for j,f in enumerate([30,50]):
    v=a['pipe'+str(f)].reshape(71,211,-1)
    for i,unit in enumerate(['速度 / (m/s)','压力 / Pa','流动电位 / μV','感应电位 / μV']):
        ax=axs[i,j];panel(ax,np.linspace(0,2.8,211),np.linspace(-19.95,19.95,71),v[:,:,i]*[1,1,1e6][i] if i<3 else a['mot'+str(f)][:,0].reshape(71,211)*1e6,str(f)+' Hz  '+unit,['轴向距离 / m','横向坐标 / mm'],div=i==3)
        if i==0:ax.streamplot(np.linspace(0,2.8,211),np.linspace(-19.95,19.95,71),v[:,:,4],v[:,:,5]*1e3,color='white',density=(.58,.26),linewidth=.5,arrowsize=.6)
save(fig,'pipe')
fig,axs=plt.subplots(1,3,figsize=(7.55,3.3),layout='constrained')
v=a['roll'].reshape(121,101,-1);x=np.linspace(-.27,.27,101);z=np.linspace(.007,.003+.18/np.pi/.275**2,121)
panel(axs[0],x,z,np.hypot(v[:,:,0],v[:,:,1])*1000,'循环速度 / (mm/s)',['x / m','z / m'])
axs[0].streamplot(x,z,v[:,:,0],v[:,:,1],color='white',linewidth=.6,density=.65,arrowsize=.65)
v=a['section1'].reshape(151,151,-1)
panel(axs[1],np.linspace(-.273,.273,151),np.linspace(.006,.761,151),v[:,:,0]*1e9,'桶内电位 / nV',['y / m','z / m'],div=True)
room(axs[2],1,'电场模 / (V/m)',(1e-12,1e-7))
for ax in axs:ax.set_aspect('equal')
save(fig,'roll')
fig,axs=plt.subplots(1,3,figsize=(7.6,2.54),layout='constrained')
d=np.linspace(.5,4.5,81)
for j,ks in enumerate([[30,50],[4000,8000,12000],[1]]):
    ax=axs[j]
    for i,k in enumerate(ks):
        e=mag(a['10B'+str(k)][:81]);sel=[30,50,70]
        lab=str(k)+' Hz' if j==0 else str(k//1000)+' kHz'
        ax.semilogy(d,e*[K,1,K][j],label=lab,color=['#006e89','#c05621','#6756a3'][i],markevery=sel,marker='o',ms=3,lw=1.2)
        print(k,e[sel],K*e[sel],*[np.round(100*(mag(a[p+str(k)][sel])/e[sel]-1),2) for p in ['10F','8B']])
    if j!=2:ax.legend(fontsize=8,frameon=False)
    ax.axvline(1.5,color='.5',ls=':',lw=.9);ax.grid(alpha=.18)
    ax.set(xlabel='距桶壁距离 / m',xticks=[1,2,3,4])
    ax.set_title(['基波电荷差 / C','共模场强系数 / m⁻¹','运动感应电荷差 / C'][j],fontsize=10)
save(fig,'line')

import csv
with open('pump_points.csv','w',newline='') as file:
    w=csv.writer(file,lineterminator='\n')
    w.writerow(['source','Hz','wall_distance_m','field_V_per_m','charge_C','mesh_change_pct','domain_change_pct'])
    for k in (1,30,50,4000,8000,12000):
        for i in range(30,71,20):
            val,fine,small=[mag(a[g+str(k)][i]) for g in ('10B','10F','8B')]
            w.writerow(['tank_roll' if k==1 else 'phase_rms' if k<100 else 'common_1V',.001 if k==1 else k,(i+10)//20,val,K*val,100*(fine/val-1),100*(small/val-1)])
