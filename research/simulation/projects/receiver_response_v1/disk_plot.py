from pathlib import Path
src=Path('field_maps.py').read_text(encoding='utf-8-sig')
exec(src[:src.index("p=Path(")])
from scipy.interpolate import RegularGridInterpolator
from scipy.integrate import solve_ivp
a=np.load('disk.npz')
s,r,u,v,t=[a[k] for k in 'sruvt']
F=RegularGridInterpolator((s,r),np.stack([u,v,t],-1))
fig=plt.figure(figsize=(7.1,5.1),layout='constrained')
ax=fig.add_subplot(211,projection='3d',computed_zorder=False)
th=np.linspace(0,2*np.pi,100)
ax.plot_surface(np.zeros((2,100)),np.outer([0,1.1],np.cos(th)),np.outer([0,1.1],np.sin(th)),color='steelblue',alpha=.4)
def rhs(x,h):
 U,V,T=F([[x,h[0]]])[0]
 return np.array([V,T/h[0]])/(3+U)
for rad,col in [(.5,'#dc5428'),(1,'#1263a3'),(1.55,'#148977')]:
 b=solve_ivp(rhs,(-1,22),[rad,0],max_step=.05)
 for q in np.arange(6)*np.pi/3:
  R,H=b.y
  ax.plot(b.t,R*np.cos(H+q),R*np.sin(H+q),color=col,lw=1)
ax.set(xlabel='s / m',ylabel='',zlabel='z + 20 / m',xlim=(-1,22),yticks=[],zticks=[-1,0,1])
ax.set_box_aspect((5,1,1),zoom=1.45);ax.view_init(14,-64)
for j,A in enumerate([u,t]):
 ax=fig.add_subplot(2,2,3+j)
 for k in [1,3,5,10]:
  ax.plot(r,A[np.argmin(abs(s-k*2.2))],label=str(k)+'D')
 ax.set(xlim=(0,4),xlabel='r / m',ylabel=['轴向速度增量 / (m/s)','切向速度 / (m/s)'][j]);ax.grid(alpha=.2);ax.legend(frameon=False)
save(fig,'disk')
fig,axs=plt.subplots(2,1,figsize=(7.1,3.6),layout='constrained')
for ax,A,title in zip(axs,[u,t],['轴向速度增量','切向速度']):
 im=ax.contourf(s[120:641],np.r_[-r[80:0:-1],r[:81]],np.c_[A[120:641,80:0:-1],A[120:641,:81]].T,25,cmap='turbo')
 ax.plot([0,0],[-1.1,1.1],'k-',lw=2);ax.set(ylabel='z + 20 / m',title=title+' / (m/s)');fig.colorbar(im,ax=ax,format='%.2f')
axs[-1].set_xlabel('s / m')
save(fig,'disk_flow')
