from pathlib import Path
src=Path('field_maps.py').read_text(encoding='utf-8-sig')
exec(src[:src.index("p=Path(")])
p=Path('field_samples.npz')
exec(src[src.index('d=np.load(p)'):src.index('fig,axs=plt.subplots')])
rows=[l.split(',') for l in Path('diskout.log').read_text(errors='ignore').splitlines()]
def arr(k,i):return np.array([l[-3:] for l in rows if l[:2]==[k,i]],float)
def diff(i):
 return (arr('LINE',i)-arr('LINE',i[0]+'0'))*K
for i in ['d1','d2','f1']:
 if len(arr('LINE',i))==0:continue
 v=np.linalg.norm(diff(i),axis=1)[10:91]
 print(i,x[::2][v.argmax()],v.max(),v[50]/v.max(),np.linalg.norm(arr('ICCP_RX','paired_'+i)-arr('ICCP_RX','paired_'+i[0]+'0'),axis=1))
key='f' if len(arr('LINE','f1')) else 'd'
if key=='f':print('error',np.linalg.norm(diff('d1')-diff('f1'))/np.linalg.norm(diff('f1')))
fig,axes=plt.subplots(3,1,figsize=(7,5.2),layout='constrained',sharex=True)
for j,ax in enumerate(axes):
 for i in [['5','10','20'],['shaft'],['wake']][j]:
  a=norm(delta('AIR',i))[70,::2]*K if j<2 else np.linalg.norm(diff(key+'1'),axis=1)[10:91]
  ax.plot(x[::2],a*10**[20,22,24][j],label=i+' A')
 if not j:ax.legend(frameon=False,ncol=3)
 ax.set_ylabel(['保护电流 / 10⁻²⁰ C','轴系基波 / 10⁻²² C','运动感应 / 10⁻²⁴ C'][j])
 ax.grid(alpha=.22);ax.set_ylim(bottom=0);ax.set_xlim(-100,60)
axes[-1].set_xlabel('x / m')
save(fig,'disk_lines')
if not Path('diskmapsout.log').exists():quit()
data={}
for l in Path('diskmapsout.log').read_text(errors='ignore').splitlines():
 b=l.split(',')
 if b[0] in ['WET','AIR']:data.setdefault(b[0]+b[1],[]).append(b[3:])
a={k:np.array(b,float).reshape(101,161,-1) for k,b in data.items()}
np.savez_compressed('disk_fields.npz',**a)
w=a['WET'+key+'1']-a['WET'+key+'0']
e=norm(a['AIR'+key+'1']-a['AIR'+key+'0'])
print('surface',np.nanmin(w[-1,:,0]),np.nanmax(w[-1,:,0]),'air',np.nanmax(e))
fig,axs=plt.subplots(2,2,figsize=(7.2,4.4),layout='constrained')
for j,(ax,z,title) in enumerate(zip(axs.flat,[-160*w[:,:,5],160*w[:,:,4],1e6*w[:,:,0],1e9*e],['纵向运动电流密度 / (μA/m²)','横向运动电流密度 / (μA/m²)','电位增量 / μV','空气侧电场增量模 / (nV/m)'])):
 y=np.linspace(-50,0,101) if j<3 else np.arange(-50,51)
 im=ax.pcolormesh(x,y,z,shading='auto',cmap='turbo' if j==3 else 'RdBu_r',rasterized=True)
 if j<3:
  v=np.nanmax(abs(z));im.set_clim(-v,v)
 ax.set(xlim=(-86,-24) if j<2 else (-100,45),ylim=(-25,-15) if j<2 else (y[0],y[-1]),xlabel='x / m',ylabel='z / m' if j<3 else 'y / m',title=title)
 fig.colorbar(im,ax=ax,format='%.2g',shrink=.8)
save(fig,'disk_field')