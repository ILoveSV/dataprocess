import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import splu
# Linearized actuator disk, streamfunction divided by r
def solve(ds,dr):
 s=np.arange(-8,64+ds/2,ds)
 r=np.arange(dr,10,dr)
 n,m=len(s),len(r)
 I=sp.eye(m)
 def tri(N,d):return sp.diags(d,[-1,0,1],shape=(N,N),format='lil')
 L=tri(n,[1,-2,1])/ds**2
 L[-1,-1]=-1/ds**2
 D=tri(n,[-1,0,1])/(2*ds)
 D[-1,-2:]=[-1/ds,1/ds]
 R=tri(m,[1,-2,1])/dr**2+sp.diags(1/r)@tri(m,[-1,0,1])/(2*dr)-sp.diags(r**-2)
 A=sp.kronsum(R,L,format='lil')
 B=3*sp.kron(D,I)-.09*A
 B=B.tolil()
 for a in (A,B):
  for i in range(m):a.rows[i]=[i];a.data[i]=[1.]
 q=r/1.1
 g=np.exp(-(s[:,None]/.15)**2)/(.15*np.sqrt(np.pi))
 f=3*g*np.maximum(1-q*q,0)
 b=splu(B.tocsc())
 w=b.solve((-np.gradient(f,dr,axis=1,edge_order=2)).ravel())
 t=b.solve((1.5*f*q).ravel()).reshape(n,m)
 p=sp.linalg.spsolve(-A.tocsc(),w).reshape(n,m)
 p=np.pad(p,((0,0),(1,0)))
 u=np.gradient(p,dr,axis=1)+p/np.r_[1,r]
 u[:,0]=2*p[:,1]/dr
 v=-np.gradient(p,ds,axis=0)
 t=np.pad(t,((0,0),(1,0)))
 for x in [1,3,5,10]:
  i=round((8+2.2*x)/ds)
  print(x,u[i,0],t[i].max(),np.interp(u[i,0]/2,u[i,::-1],np.r_[0,r][::-1]))
 return s,np.r_[0,r],u,v,t
solve(.1,.1)
s,r,u,v,t=solve(.05,.05)
np.savez_compressed('disk.npz',s=s,r=r,u=u,v=v,t=t)
S,R=np.meshgrid(s,r,indexing='ij')
ix=np.s_[::2,::2]
np.savetxt('velocity.txt',np.stack([a[ix].ravel() for a in (S,R,u,v,t)],1),fmt='%.9g')
