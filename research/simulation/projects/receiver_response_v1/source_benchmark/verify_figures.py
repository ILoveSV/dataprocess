"""Run with Python + matplotlib after ChapterThree.java; see README."""
from pathlib import Path
import numpy as np
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from matplotlib.patches import Circle,Rectangle
import gzip,sys,math
import io
root=Path(__file__).resolve().parent
out=root.parents[2]/"results"/"chapter3"
data={}
for line in (Path(sys.argv[1]).read_text(encoding="utf-8-sig",errors="replace") if len(sys.argv)>1 else gzip.open(root/"chapter3_samples.csv.gz","rt").read()).splitlines():
    k,_,v=line.partition(',')
    if k in ('air_line','dry','wet','tri','sphere','CHECK'):
        data.setdefault(k,[]).append(v)
def read(k):
    return np.loadtxt(io.StringIO('\n'.join(data[k])),delimiter=',')
plt.rcParams.update({'font.family':'SimSun','font.size':10,'mathtext.fontset':'stix','axes.unicode_minus':False,
 'pdf.fonttype':42,'axes.spines.top':False,'axes.spines.right':False,'axes.linewidth':.7})
blue='#005d87';red='#b63214'
def save(n):
    plt.savefig(out/('verify_'+n+'.pdf'),bbox_inches='tight',pad_inches=.045,dpi=350)
    plt.close()
fig,ax=plt.subplots(figsize=(6.1,2.35))
ax.axis('off');ax.set(xlim=(-5,5),ylim=(-3,3.5))
for y,h,c,name in [(0,2.8,'#f6f4ed','空气'),(-2,2,'#e1f0f7','海水'),(-3,1,'#dedbd6','海底')]:
    ax.add_patch(Rectangle((-4.9,y),9.8,h,facecolor=c,edgecolor='#536577',lw=.65))
    ax.text(-4.65,y+h*.5,name,va='center')
ax.text(-3.25,1.92,r'$\nabla^2\varphi_{\mathrm{a}}=0$')
ax.text(0,.12,r'$\varphi_{\mathrm{a}}=\varphi_{\mathrm{w}}$',ha='center',va='bottom')
ax.text(4.7,.12,'水面  '+r'$z=0$',ha='right',va='bottom')
ax.text(4.7,-1.9,r'$z=-H$',ha='right',va='bottom')
ax.text(0,-2.6,'电位与法向电流密度连续',ha='center')
ax.plot([-3.15,4],[1.12]*2,'--',lw=1,c=blue)
ax.scatter([1.45],[1.12],c=red,s=24);ax.text(1.45,1.54,'空气侧测点',ha='center')
ax.text(4,1.45,'测线',ha='right')
for x,c,t in [(-1.55,blue,'回流区'),(1.55,red,'注流区')]:
    ax.scatter(x,-1,s=55,c=c);ax.text(x,-1.68,t,ha='center')
ax.annotate('',(-1.37,-1),(1.37,-1),arrowprops=dict(arrowstyle='->',color='#415163',connectionstyle='arc3,rad=.25'))
ax.text(0,3,'远端截断边界',ha='center')
save('domain')
tri=read('tri').reshape(-1,3,3)*1000
print('mesh radii',np.unique(np.round(np.linalg.norm(tri[:,0],axis=1),2))[:10])
fig,axs=plt.subplots(1,2,figsize=(6.1,2.65),layout='constrained')
for ax,r,txt in zip(axs,[10,1],['（a）外边界','（b）导体球面']):
    t=tri[(abs(np.linalg.norm(tri[:,0],axis=1)-r)<.01)&(tri[:,:,1].mean(1)<0)]
    ax.add_collection(PolyCollection(t[:,:,[0,2]],fc='#eff6fa',ec='#21445c',lw=.26))
    ax.set(xlim=(-r*1.04,r*1.04),ylim=(-r*1.04,r*1.04),aspect='equal',xlabel=r'$x\ /\ \mathrm{mm}$',ylabel=r'$z\ /\ \mathrm{mm}$')
    ax.set_title(txt,fontsize=10)
save('mesh')
sp=read('sphere')
fig,(a,b)=plt.subplots(1,2,figsize=(6.1,2.42),layout='constrained',gridspec_kw={'width_ratios':[1,1.5]})
x,z=np.meshgrid(np.linspace(-1.6,1.6,301),np.linspace(-1.6,1.6,301))
r=np.hypot(x,z);pot=-z*(1-1/np.maximum(r,1)**3)
a.contour(x,z,pot,levels=np.arange(-1.4,1.41,.2),colors='#637383',linewidths=.56)
a.add_patch(Circle((0,0),1,fc='white',ec='none'))
ang=np.linspace(0,2*np.pi,500)
a.scatter(np.sin(ang),np.cos(ang),c=3*8.8541878128*np.cos(ang),s=7,cmap='RdBu_r')
a.text(0,.46,'+',color=red,ha='center',fontsize=16);a.text(0,-.65,r'$-$',ha='center',color=blue,fontsize=16)
a.set(aspect='equal',xlabel=r'$x\ /\ \mathrm{mm}$',ylabel=r'$z\ /\ \mathrm{mm}$')
t=np.arange(181)
b.plot(t,8.8541878128*(1+2/1.002**3)*np.cos(np.deg2rad(t)),color=blue,label='解析解')
b.scatter(t[::10],sp[::10,3]*1e12,facecolors='white',edgecolors=red,s=18,label='有限元解',zorder=3)
b.set(xlim=(0,180),xticks=np.arange(0,181,45),xlabel=r'极角 $\theta\ /\ (^\circ)$',ylabel=r'$\varepsilon_0 E_r\ /\ (\mathrm{pC}\cdot\mathrm{m}^{-2})$')
b.legend(frameon=False,fontsize=9);b.axhline(0,color='.6',lw=.5)
save('sphere')
K=6*math.pi*8.8541878128e-12*1e-6



def images(x, z, k, air=False, terms=60):
    factor = 50 / (4 * math.pi * 4)
    potential, ex, ey, ez = ([], [], [], [])
    for n in range(-terms, terms + 1):
        weight = k ** abs(n)
        for original_z in (200*n - 50, 200*n + 50):
            image_z = -abs(original_z) if air else original_z
            dz = z - image_z
            for sign in (1, -1):
                dx, y = x - 25*sign, .137
                r = math.hypot(dx, y, dz)
                a = factor * sign * weight
                potential.append(a / r)
                for acc, d in zip((ex, ey, ez), (dx, y, dz)):
                    acc.append(K * a * d / r**3)
    return tuple(math.fsum(v) for v in (potential, ex, ey, ez))



line=read('air_line')
u=read('wet');v=read('dry')
q=read('CHECK')
print('sphere errors (%)',100*abs(q[:,1]/q[:,3]-1))
assert line.shape==(41,7) and len(sp)==181 and len(u)+len(v)==32761
assert all(np.isfinite(arr).all() for arr in (line,u,v,sp))
fig,ax=plt.subplots(figsize=(6.2,2.95),layout='constrained')
g=np.vstack((u,v)).reshape(-1,181,4)
im=ax.pcolormesh(g[:,:,0],g[:,:,2],g[:,:,3]*1000,cmap='RdBu_r',vmin=-35,vmax=35,shading='auto',rasterized=True)
for z in [0,-100]:ax.axhline(z,color='#282828',lw=.75)
ax.plot([0,180],[1,1],ls='--',color='black',lw=.95)
ax.text(72,10,'空气侧测线',size=9)
for zz,name in [(30,'空气'),(-52,'海水'),(-115,'海底')]:ax.text(-173,zz,name,size=9)
for xx,t in [(-25,'−'),(25,'+')]:
    ax.scatter(xx,-50,s=52,fc='white',ec='k',lw=.6)
    ax.text(xx,-50,t,ha='center',va='center',fontsize=8,fontfamily='DejaVu Sans')
ax.set(xlabel=r'$x\ /\ \mathrm{m}$',ylabel=r'$z\ /\ \mathrm{m}$',xlim=(-180,180),ylim=(-120,59))
fig.colorbar(im,ax=ax,extend='both',label=r'$\varphi\ /\ \mathrm{mV}$')
save('layer')
ref=np.array([images(x,1,.5,air=True) for x in line[:,0]])
bvec=line[:,4:]*K
err=np.linalg.norm(bvec-ref[:,1:],axis=1)/np.linalg.norm(ref[:,1:],axis=1)*100
print("errors",err.max(),line[err.argmax(),0],np.median(err),max(err[[8,15,25,40]]))
print("voltage peak",line[line[:,3].argmax()],max(abs(line[:,3]-ref[:,0])))
print("sample",line[[0,8,40]],np.linalg.norm(bvec,axis=1)[[0,8,40]])
np.savetxt(root/'verification_line.csv',np.c_[line,ref,bvec,err],delimiter=',',header='x_m,y_m,z_m,Va_V,Ex_Vm,Ey_Vm,Ez_Vm,Va_ref_V,bx_ref_C,by_ref_C,bz_ref_C,bx_C,by_C,bz_C,vector_error_pct',comments='',fmt='%.12g')
xx=np.linspace(0,200,401)
rr=np.array([images(x,1,.5,air=True) for x in xx])
fig,axs=plt.subplots(2,2,figsize=(6.2,4.35),layout='constrained')
for ax,i,lab in zip(axs.flat,[0,1,3,4],[r'$\varphi_{\mathrm{a}}\ /\ \mathrm{mV}$',r'$E_x\ /\ (\mathrm{mV}\cdot\mathrm{m}^{-1})$',r'$E_z\ /\ (\mathrm{mV}\cdot\mathrm{m}^{-1})$',r'$|\mathbf{b}|\ /\ (10^{-20}\,\mathrm{C})$']):
    if i==4:
        theory=np.linalg.norm(rr[:,1:],axis=1)*1e20
        fem=np.linalg.norm(bvec,axis=1)*1e20
    else:
        theory=rr[:,i]*1000/(K if i else 1)
        fem=line[:,i+3]*1000
    ax.plot(xx,theory,c=blue,lw=1.3,label='镜像级数解')
    ax.scatter(line[:,0],fem,s=11,facecolors='white',edgecolors=red,lw=.7,zorder=3,label='有限元解')
    ax.set(xlim=(-3,203),xticks=[0,50,100,150,200],xlabel=r'$x\ /\ \mathrm{m}$',ylabel=lab)
    ax.grid(color='#dddddd',lw=.45)
axs[1,1].legend(frameon=False,fontsize=8)
save('compare')
