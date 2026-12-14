import csv
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.font_manager import fontManager
root=Path(__file__).resolve().parents[2] / "projects"
dest=Path(__file__).resolve().parent
fontManager.addfont("C:/Windows/Fonts/simsun.ttc")
plt.rcParams.update({"font.family":["DejaVu Sans","SimSun"],"font.size":10,"axes.spines.top":False,"axes.spines.right":False,"legend.frameon":False,"pdf.fonttype":42})
def rows(p):
    with (root/p).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))
def save(name):
    plt.tight_layout()
    plt.savefig(dest/("ch3_"+name+".pdf"),bbox_inches="tight",pad_inches=.06)
    plt.close()
def panel():
    fig,ax=plt.subplots(figsize=(5.6,2.7))
    ax.grid(axis="y",alpha=.23)
    return ax
for i,(file,key,x,labels,ylabel,xlabel) in enumerate([
("generic_hull_charge","depth_m","height_m",[10,15,20,25,30,40],r"$\|\mathbf{b}\|/I$ ($10^{-21}$ C/A)","接收高度 (m)"),
("ball_spatial_to_time","illustrative_velocity_m_per_s","time_s",[1,2],r"$\|\mathbf{b}\|$ ($10^{-21}$ C)","时间 (s)")]):
    data=rows("receiver_response_v1/"+file+".csv")
    ax=panel()
    for j,d in enumerate(labels):
        sub=[r for r in data if float(r[key])==d]
        ax.plot([float(r[x]) for r in sub],[float(r["b_norm_C" if i else "b_norm_C_per_A"])*1e21 for r in sub],marker="os^Dvx"[j],ms=4,markevery=6 if i else 1,ls="--" if j%2 else "-",label=str(d)+(" m/s" if i else " m"))
    ax.set(xlabel=xlabel,ylabel=ylabel)
    ax.legend(ncol=3 if not i else 2,loc="lower center",bbox_to_anchor=(.5,1))
    save(str(i))
from matplotlib.patches import Circle, Rectangle, Polygon, Wedge, Ellipse

def layout(width,height,limits):
    _,ax=plt.subplots(figsize=(width,height))
    ax.set_aspect("equal")
    ax.axis("off")
    ax.axis(limits)
    return ax

def arrow(a,b,label,offset):
    ax.annotate("",xy=b,xytext=a,arrowprops=dict(arrowstyle="<->",color="#283c4a"))
    ax.text((a[0]+b[0])/2+offset[0],(a[1]+b[1])/2+offset[1],label,ha="center",va="center")

ax=layout(5.6,2.45,(-2.65,2.65,-1.2,1.2))
for angle,color in [(0,"#f8c5a9"),(180,"#b7dbef")]:
    ax.add_patch(Wedge((0,0),1,angle,angle+180,fc=color,ec="#213c52"))
ax.add_patch(Ellipse((0,0),2,.31,fc="white",alpha=.6,ec="#213c52",ls="--"))
for y,sign in [(.51,"+"),(-.51,"-")]:
    ax.text(0,y,r"$Q_z^"+sign+"$",ha="center",va="center",fontsize=13)
for x in [-1.55,1.55]:
    ax.annotate("",xy=(x,.86),xytext=(x,-.86),arrowprops=dict(arrowstyle="->",color="#1b544c",lw=1.5))
ax.text(-1.95,.0,r"$E_z$")
ax.text(1.72,0,r"$\Delta Q_z$"+"\n"+r"$=Q_z^+-Q_z^-$",va="center")
ax.text(-1.2,-1.12,"a = 1 mm")
save("sphere")

ax=layout(3.3,3.2,(-12,12,-15,12))
for x,y,name,c in [(-4,-2,"A","#b64b23"),(4,-2,"B","#196b72"),(0,5,"C","#26578c"),(0,-9,"PE","#478240")]:
    ax.add_patch(Circle((x,y),3,fc=c))
    ax.text(x,y,name,ha="center",va="center",color="white",weight="bold",fontsize=13)
arrow((-4,2),(4,2),"",(0,0))
ax.text(5,3,"8 mm",fontsize=12)
ax.text(0,-14,"r = 3 mm",ha="center",fontsize=12)
save("cores")

ax=layout(6.1,3.25,(-1.48,3.52,-.15,2.52))
ax.plot([-1.4,3.4],[0,0],color="0.4")
ax.add_patch(Polygon([(-.86,0),(.86,0),(.86,1.79),(.27,2.01),(.27,2.1),(-.27,2.1),(-.27,2.01),(-.86,1.79)],fc="#daedf5",ec="#214d71",lw=1.8))
for w,z,h in [(.15,1.27,.22),(.12,1,.27)]:
    ax.add_patch(Rectangle((-w/2,z),w,h,fc="#f7c085",ec="#743d20"))
ax.annotate("密封针板装置",xy=(.07,1.4),xytext=(1.02,1.83),arrowprops=dict(arrowstyle="->"))
ax.text(0,.45,"盐水  4 S/m",ha="center")
ax.plot(2.86,.9,"o",color="#a73d26")
ax.text(2.86,1.08,"接收点",ha="center")
arrow((.86,.9),(2.86,.9),"2 m",(0,.13))
arrow((2.86,0),(2.86,.9),"0.9 m",(.31,0))
arrow((-.43,0),(-.43,1),"1 m",(-.22,.2))
ax.plot([-.53,0],[1,1],"k:",lw=.9)
ax.text(0,2.28,"水塔中心剖面",ha="center")
save("tower")
ax=panel()
data=[r for r in rows("tower_4t_geometry/cylindrical_needle_plate_v1/nominal_ball_charge.csv") if float(r["dial_kV"])==10]
for j,(key,name) in enumerate([("balanced_b_C","对地对称"),("plate_ground_b_C","板接地"),("isolated_b_C","理想隔离")]):
    ax.semilogy([i+.08*(j-1) for i in range(3)],[float(r[key]) for r in data],"os^"[j],ms=7,label=name)
ax.set_xticks(range(3),["空气轴向","空气侧向","盐水塔外"])
ax.set(xlim=(-.5,2.5),ylabel=r"$\|\mathbf{b}\|$ (C)")
ax.legend(ncol=3,loc="lower center",bbox_to_anchor=(.5,1))
save("bounds")


