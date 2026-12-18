from pathlib import Path
import numpy as np
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
mpl.rcParams.update({'font.family':['Times New Roman','SimSun'],'font.size':10,'pdf.fonttype':42})
out=Path('../../../../../thesis/论文终稿/figs')
def save(name):
 plt.savefig(out/('cell_'+name+'.pdf'),bbox_inches='tight',pad_inches=.045,dpi=250);plt.close()
def fig(n=2,h=2.55):return plt.subplots(n//2,2,figsize=(7.1,h*n/2),layout='constrained')[1].flatten()
def norm(a):return np.linalg.norm(a[...,4:],axis=-1)
data={}
for file in ['Box35','Details35','Round35','Lead35','Maps35']:
 p=Path(file+'.out')
 if not p.exists():continue
 for line in p.read_text(errors='ignore').splitlines():
  b=line.split(',')
  if b[0] not in ['ROUND','STAT','LINE','GAP','ARC','AIR','PLAN','WET']:continue
  if file=='Details35' and b[0] not in ['GAP','ARC'] or file=='Box35' and b[0]=='GAP':continue
  data.setdefault(b[0]+b[1],[]).append(b[2:])
D={k:np.array(a,float) for k,a in data.items()}
for f in Path('.').glob('*_ppr_?m.csv'):
 D[f.stem]=np.array(f.read_text(errors='ignore').splitlines()[-1].split(','),float)
if D:np.savez_compressed('samples35.npz',**D)
else:D=np.load('samples35.npz')
K=6*np.pi*8.8541878128e-18
g,q=D['STATbase0'][0];c=-q/(D['STATbase1'][0,1]-q);U=.035/g
def arr(tag,nx,v=0):
 a=D[tag+'base0'].copy()
 if v:a[:,3:]+=v*(D[tag+'base1'][:,3:]-a[:,3:])
 a[:,3:]*=U
 return a.reshape(-1,nx,7)
print('U c',U,c)
for t in ['base0','wide0','fine0']:
 if 'LINE'+t in D:print(t,norm(D['LINE'+t].reshape(5,71,7)[1])[[0,30,50,70]]*.035/D['STAT'+t][0,0])
def cloud(ax,x,y,z,title,yl='z / mm',xl='x / mm',log=False):
 im=ax.pcolormesh(x,y,z,cmap='turbo',shading='auto',rasterized=True,norm=mpl.colors.LogNorm(1e-4,200) if log else None)
 ax.set(xlabel=xl,ylabel=yl,title=title);plt.colorbar(im,ax=ax,pad=.02,shrink=.86)
a=arr('WET',201);x=a[0,:,0]*1000;z=a[:,0,2]*1000
mask=(((x+37.5)**2+(z[:,None]-54.5)**2)<50**2)|(((x-75)**2+(z[:,None]-54.5)**2)<12.5**2)
mask |= (((x+37.5)**2+(z[:,None]-54.5)**2)<51.6**2)&((x<0)|(abs(z[:,None]-54.5)>46.6))
a[mask,3:]=np.nan
ax,b=fig()
cloud(ax,x,z,a[:,:,3],'水体电位 / V')
cloud(b,x,z,norm(a),'电场强度 / (V/m)')
b.streamplot(x,z,a[:,:,4],a[:,:,6],color='white',density=.75,linewidth=.6,arrowsize=.7)
save('water')
if 'ARCbase0' in D:
 a=arr('ARC',101);th=np.linspace(-1.15,1.15,61)[:,None]
 j=-.005*(a[:,:,4]*np.cos(th)+a[:,:,6]*np.sin(th))
 ax,b=fig()
 cloud(ax,a[0,:,1]*1000,th[:,0]*50,j,'窗口近壁法向电流密度 / (A/m²)','弧长 / mm','y / mm')
 a=arr('GAP',101)
 cloud(b,a[0,:,0]*1000,a[:,0,1]*1000,.005*norm(a),'电极间传导电流密度 / (A/m²)','y / mm')
 print('J',j[30,50],j[30,0],.005*norm(a)[50,[0,50,100]])
 save('current')
ax=fig(4,2.15)
for i,(v,l) in enumerate([(0,'平衡差模'),(c,'浮置'),(.5,'钢管接地'),(-.5,'石墨接地')]):
 a=arr('LINE',71,v);e=norm(a)
 print(l,e[1,[0,30,50,70]],K*e[1,30])
 ax[2].semilogy(a[1,:,0]-.104,e[1]*K,['-','--','-.',':'][i],label=l)
 if i<2:
  a=arr('AIR',161,v)
  cloud(ax[i],a[0,:,0],a[:,0,2]+.004,norm(a),l+'场强 / (V/m)','高度 / m','x / m',True)
a=arr('LINE',71)
for i in [0,1,3,4]:ax[3].semilogy(a[i,:,0]-.104,K*norm(a)[i],label=str(round(a[i,0,2]+.004,2))+' m')
for b in ax[2:]:
 b.set(xlabel='距箱壁距离 / m',ylabel='半球电荷差 / C');b.legend(frameon=False,fontsize=8);b.grid(alpha=.2)
save('air')
a,b=fig()
for ax,v in zip((a,b),(0,c)):
 s=arr('PLAN',161,v)
 cloud(ax,s[0,:,0],s[:,0,1],norm(s),('平衡差模' if not v else '浮置')+'场强 / (V/m)','y / m','x / m',True)
save('plan')
def params(name):
 G=D['STAT'+name][0,0]
 return 1/G,np.array([D[name+'_ppr_'+str(i)+'m'][-1] for i in [2,3,4]])*K/G
r,k=params('gap_g010')
for I in [.01,.05,.1,.2,.5,1,3]:print(I,r*I,k[0]*I)
a,b,c1,f=fig(4,1.95)
for ax,T,dt,levels,factor in [(a,150,30,[0,.1,0,.1,0],1e18),(b,270,30,[0,.01,0,.05,0,.1,0,.2,0],1e18),(c1,100,10,[.1,0]*5,1e18),(f,180,5,[0]*6+[1,0]*12+[0]*6,1e18)]:
 ax.stairs(np.array(levels)*k[0]*factor,np.arange(0,T+1,dt),lw=1.3)
 ax.set(xlim=(0,T),ylim=(0,max(levels)*k[0]*factor*1.18),xlabel='时间 / s',ylabel='电荷差 / 10⁻¹⁸ C')
 ax.grid(alpha=.22)
save('time')
ds=[10,20,50,100,200,300]
ids=['gap_g%03d'%i for i in ds]
for name in ids:
 if 'STAT'+name in D:print(name,params(name))
if not all('STAT'+i in D for i in ids):quit()
a,b=fig()
a.plot(ds,[params(i)[0] for i in ids],'o-')
a.set(ylabel='等效电阻 / Ω')
for j in range(3):b.plot(ds,[params(i)[1][j]*1e17 for i in ids],'o-',label=str(j+2)+' m')
b.legend(frameon=False);b.set(ylabel='电荷差 / 10⁻¹⁸ C')
for ax in (a,b):ax.set(xlabel='电极净距 / mm');ax.grid(alpha=.25)
save('distance')
if 'ROUNDgap_g200' in D:
 fig1,axes=plt.subplots(2,3,figsize=(7.2,3.65),layout='constrained')
 for i,gap in enumerate([10,50,200]):
  tag='gap_g%03d'%gap
  s=D['ROUND'+tag].reshape(161,241,7);x=s[:,:,0];z=s[:,:,2];X=(gap+62.5)/2000
  mask=((x-.055+X)**2+(z-.4555)**2<.052**2)|((abs(x-.055-X)<.013)&(z>=.302))|((abs(x-.055-X)<.016)&(z>.502))
  s[mask,3:]=np.nan
  for j,vv in enumerate([s[:,:,3],norm(s)*.05]):
   ax=axes[j,i];im=ax.pcolormesh(x,z,vv*params(tag)[0]*.1,cmap=['RdBu_r','turbo'][j],rasterized=True,shading='auto',norm=mpl.colors.LogNorm(.03,20) if j else mpl.colors.Normalize(-4,4))
   ax.set_aspect('equal');ax.set(xlabel='x / m',ylabel='z / m' if i==0 else '')
   if not j:ax.set_title(str(gap)+' mm')
   if i==2:fig1.colorbar(im,ax=axes[j],label=['电位 / V','电流密度 / (A/m²)'][j],shrink=.85)
 save('round')
