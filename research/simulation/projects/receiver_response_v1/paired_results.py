"""Compare COMSOL runs on the same mesh before taking norms. Run from this directory."""
from pathlib import Path
import numpy as np
import csv,io
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
root=Path(__file__).resolve().parent
def parse(name):
    p=root/(name+'out.log')
    if not p.exists():return []
    raw=p.read_bytes()
    return list(csv.reader(io.StringIO(raw.decode('utf-16' if raw[:2]==b'\xff\xfe' else 'utf-8-sig',errors='replace'))))
def save(name,header,rows):
    with (root/(name+'.csv')).open('w',newline='',encoding='utf8') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(header.split(','))
        w.writerows(rows)
def mag(x):return np.linalg.norm(x,axis=-1)
def rel(x,y):return mag(x-y)/mag(y)
a={};rx={};trace={};line={}
mesh={};air={}
for f in ['paired']:
    for r in parse(f):
        if not r:continue
        if r[0]=='MESH':mesh[r[1]]=tuple(r[2:])
        if r[0]=='AIRGRID':air[r[1][7:]]=tuple(r[2:])
        if r[0]=='AUDIT':a[r[1]]=np.array(r[2:],float)
        if r[0]=='ICCP_RX':rx.setdefault(r[1][7:],[]).append(np.array(r[3:],float))
        if r[0]=='ICCP_TRACE':trace[r[1][7:]]=np.array(r[3:],float)
        if r[0]=='LINE':line.setdefault(r[1],[]).append(np.array(r[2:],float))
print('Cases:',list(rx))
assert len(air)==len(mesh)==14 and len(set(air.values()))==1
for flag in [True,False]:
    assert len(set(v for k,v in mesh.items() if k.endswith('Fine')==flag))==1
save('paired_mesh','case,nodes,water_node_hash,water_tet_hash,air_node_hash,air_tet_hash',[[k,*mesh[k],*air[k]] for k in rx])
for k in rx:
    rx[k]=np.array(rx[k])
    assert len(rx[k])==6 and abs(a[k][-1])<1e-8 and abs(a[k][-2])<1e-7
save('paired_circuit','case,Vm_V,Vprop_V,Isteel_A,Iprop_A,balance_A,shaft_V_residual,Va_0_V,Vwater_0_V',[[k,*a[k],*trace[k]] for k in rx])
save('paired_heights','case,h_m,bx_C,by_C,bz_C',[[k,*v] for k in rx for v in rx[k]])
phase=['high','midhigh','ref','midlow','low','midlow','ref','midhigh']
t=np.arange(8)*np.pi/4
def harm(d):
    return np.tensordot(np.cos(t)/4,np.stack([d[k] for k in phase]),axes=1)
if not all(k in rx for k in phase):quit()
v={k:d[:,1:] for k,d in rx.items()}
b=harm(v)
print('shaft 1st harmonic peak C',mag(b),'prop current A',harm(a)[3])
print('max residual',max(abs(r[-2]) for r in a.values()))
for k in ['flow','swirl']:
    if k not in v:continue
    delta=v[k]-v['ref']
    print(k,mag(delta))
    if k+'Fine' in v:
        fine=v[k+'Fine']-v['refFine']
        print('fine',mag(fine),'change',rel(delta,fine))
if 'highFine' in v and 'lowFine' in v:
    print('shaft half span mesh',rel(v['high']-v['low'],v['highFine']-v['lowFine']))
if not line:quit()
K=6*np.pi*8.8541878128e-12*1e-6
for k in line:
    line[k]=np.array(line[k])
    assert line[k].shape==(101,5) and np.isfinite(line[k]).all()
x=line['ref'][:,0]
d={k:arr[:,2:]*K for k,arr in line.items()}
print('cutpoint agreement',max(rel(d[k][60],v[k][1]) for k in d))
shaft=harm(d)
wake=d['swirl']-d['ref']
wf=d['swirlFine']-d['refFine']
axial=d['flow']-d['ref']
sf=(d['highFine']-d['lowFine'])/2
sb=(d['high']-d['low'])/2
for name,vec in [('shaft',shaft),('wake',wake),('wakeFine',wf),('axial',axial),('axialFine',d['flowFine']-d['refFine'])]:
    i=mag(vec).argmax()
    print(name,x[i],mag(vec)[i])
def dif(u,w):return np.linalg.norm(u-w)/np.linalg.norm(w)
print('line mesh wake,shaft',dif(wake,wf),dif(sb,sf))
print('half and reversal',dif(2*(d['swirlHalf']-d['ref']),wake),dif(d['ref']-d['swirlRev'],wake))
save('paired_line','case,x_m,Va_V,Ex_Vm,Ey_Vm,Ez_Vm',[[k,*r] for k in line for r in line[k]])
save('paired_sources','x_m,shaft_peak_C,shaft_halfspan_C,shaft_halfspan_fine_C,wake_C,wake_fine_C,axial_C,axial_fine_C',zip(x,*map(mag,[shaft,sb,sf,wake,wf,axial,d['flowFine']-d['refFine']])))
mpl.rcParams.update({'font.family':'SimSun','axes.unicode_minus':False,'mathtext.fontset':'stix','axes.spines.top':False,'axes.spines.right':False})
fig,axs=plt.subplots(2,2,figsize=(9,5.4),layout='constrained')
for ax1 in axs.flat:ax1.grid(color='#ddd',lw=.5)
blue='#006786';orange='#b54516'
def loop(y):return np.r_[y,y[0]]
ax=axs[0,0]
ax.plot(np.arange(9)*45,loop([-a[k][3] for k in phase]),'o-',color=blue)
ax.set(xlabel='轴转角 / (°)',ylabel='螺旋桨回流 / A',xticks=np.arange(5)*90,title='（a）轴系接触电阻调制')
ax=axs[0,1]
ax.plot(x,mag(shaft)*1e22,c=blue,label='八相位基波峰值')
ax.plot(x[::4],mag(sf)[::4]*1e22,'o',mfc='none',color=orange,label='加密网格半极差')
ax.set(xlabel='纵向位置 / m',ylabel=r'电荷差 / $10^{-22}$ C',title='（b）轴系响应');ax.legend(frameon=False)
ax=axs[1,0]
ax.plot(x,mag(wake)*1e24,c=blue,label='基准网格')
ax.plot(x[::4],mag(wf)[::4]*1e24,'o',mfc='none',color=orange,label='加密网格')
ax.set(xlabel='纵向位置 / m',ylabel=r'电荷差增量 / $10^{-24}$ C',title='（c）含旋流的规定流场');ax.legend(frameon=False)
ax=axs[1,1]
ax.plot(x,mag(axial)*1e24,c=blue,label='基准网格')
ax.plot(x,mag(d['flowFine']-d['refFine'])*1e24,c=orange,label='加密网格')
ax.set(xlabel='纵向位置 / m',ylabel=r'电荷差增量 / $10^{-24}$ C',title='（d）无旋流对照的数值残差');ax.legend(frameon=False)
fig.savefig(root/'paired_review.png',dpi=140)
fig.savefig(root/'paired_review.pdf')


# A shared coordinate frame with separate units for the two response amplitudes.
fig,aa=plt.subplots(2,1,sharex=True,figsize=(7.8,4.8),layout='constrained')
for ax in aa:
    ax.axvspan(-68,-28,color='#e0f3f1')
    ax.axvspan(-25,25,color='#f4eede')
    ax.axvline(-26.1,ls='--',color='#6b6047',lw=.8)
    ax.set(xlim=(-120,80),xticks=np.arange(-120,81,20))
    ax.grid(axis='y',lw=.4,color='#b0b0b0')
aa[0].plot(x,mag(shaft)*1e22,color=blue,lw=1.75)
aa[1].plot(x,mag(wake)*1e24,color=orange,lw=1.75)
aa[1].scatter(x[::3],mag(wf)[::3]*1e24,facecolors='none',edgecolors='#333333',s=15,zorder=4,label='局部加密')
aa[1].legend(loc='upper right',frameon=False)
for ax,values,scale in [(aa[0],shaft,1e22),(aa[1],wake,1e24)]:
    ix=mag(values).argmax()
    peak=mag(values)[ix]*scale
    ax.scatter(x[ix],peak,s=15,color='k',zorder=5)
    ax.annotate(f'{x[ix]:.0f} m',(x[ix],peak),xytext=(7,4),textcoords='offset points')
    ax.set_ylim(0,peak*1.30)
aa[0].text(-48,aa[0].get_ylim()[1]*.92,'规定流动区',ha='center')
aa[0].text(0,aa[0].get_ylim()[1]*.92,'艇体',ha='center')
aa[0].set_ylabel('轴系基波峰值\n'+r'$(10^{-22}\ \mathrm{C})$')
aa[1].set_ylabel('含旋流工况增量\n'+r'$(10^{-24}\ \mathrm{C})$')
aa[1].set_xlabel('沿艇长方向的位置 '+r'$x\ /\ \mathrm{m}$')
fig.savefig(root/'paired_profiles.png',dpi=160)
fig.savefig(root/'paired_profiles.pdf')
