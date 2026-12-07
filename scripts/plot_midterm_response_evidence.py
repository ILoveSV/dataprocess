"""Compact evidence figures for the midterm's sea-calibration results."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from build_sensor_model_figures import FS, ROOT, channels, find_raw

OUT=ROOT/"output/midterm_response_figures"
ANGLE=ROOT/"analysis/sea_angle_20261130"


def array():
    d=pd.read_csv(ANGLE/"predictions.csv")
    fig,ax=plt.subplots(1,3,figsize=(13,4.25),layout="constrained",
                       gridspec_kw={"width_ratios":[1,1,1.15]})
    angles=np.arange(0,360,45)
    for a,device in zip(ax[:2],["TC1","TC2"]):
        t=d[d.device.eq(device)&d.test.eq("response")]
        q=pd.crosstab(t.beta,t.pred).reindex(index=angles,columns=angles,fill_value=0)
        a.imshow(q,cmap="Blues",vmin=0,vmax=5)
        for i,j in zip(*np.where(q.to_numpy()>0)):
            v=q.iloc[i,j]
            a.text(j,i,v,ha="center",va="center",color="white" if v>=3 else "#18384c",fontsize=10)
        hits=(t.beta==t.pred).sum()
        a.set(title=f"{device} 激励增幅 · {hits}/40",xticks=range(8),yticks=range(8),
              xticklabels=angles,yticklabels=angles,xlabel="预测角度 (°)",ylabel="记录角度 (°)")
        a.tick_params(labelsize=8)
    tests=[("TC1","response","TC1 · 增幅"),("TC1","pre","TC1 · 只看背景"),
           ("TC2","response","TC2 · 增幅"),("TC2","pre","TC2 · 只看背景"),
           ("TC2","25_to_30","TC2 · 25日→30日"),("TC2","30_to_25","TC2 · 30日→25日")]
    a=ax[2]
    for i,(dev,test,label) in enumerate(tests):
        t=d[d.device.eq(dev)&d.test.eq(test)]
        k=(t.beta==t.pred).sum()
        a.barh(i,100*k/len(t),height=.58,color=["#447a9a","#929797","#447a9a","#929797","#aa6848","#aa6848"][i])
        a.text(100*k/len(t)+2,i,f"{k}/{len(t)}",va="center",fontsize=8)
    a.set(xlim=(0,112),yticks=range(len(tests)),yticklabels=[x[2] for x in tests],
          xlabel="准确分类比例 (%)",title="同批背景对照与跨布置检验")
    a.invert_yaxis()
    a.grid(axis="x",alpha=.17)
    fig.suptitle("阵列方位结果：同批留一不等于跨布置测角",fontsize=15)
    fig.savefig(OUT/"array_validation.png",dpi=165)


def strong():
    inv=pd.read_csv(ANGLE/"inventory_qc.csv")
    fig,ax=plt.subplots(4,2,figsize=(10.8,7.8),layout="constrained",sharey=True,sharex=True)
    for j,a in enumerate((0,90,180,225)):
        q=inv[inv.device.eq("TC1")&inv.beta.eq(a)&inv.distance.eq(1.6)&~inv.blank].sort_values("tag")
        r=q.iloc[2]
        with channels(find_raw(r.tag)) as ch:
            for i,c in enumerate((12,1)):
                x=ch[c-1][:]
                b=np.median(x[FS:int(2.8*FS)])
                step=FS//500
                z=x[:len(x)//step*step].reshape(-1,step)-b
                t=(np.arange(len(z))+.5)/500
                ar=ax[j,i]
                ar.fill_between(t,z.min(axis=1),z.max(axis=1),color="#396f8c",lw=0,alpha=.83)
                ar.axvspan(5.5,7.7,color="#dfccb4",alpha=.34)
                ar.grid(alpha=.17)
                ar.set_title(f"{a}° · CH{c}",loc="left",fontsize=9)
    for a in ax[:,0]:
        a.set_ylabel("相对电压 (V)")
    for a in ax[-1]:
        a.set_xlabel("记录时间 (s)")
    fig.suptitle("海试样件 11.30 · TC1 · 16 V · 1.6 m：同一轮角度下两个通道的全程响应",fontsize=14)
    fig.savefig(OUT/"array_raw_angle_examples.png",dpi=165)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    array()
    strong()
