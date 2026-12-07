"""File-level array response and angle separability using only window RMS."""
import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist

from haishi_20261125_battery_compare import NOMINAL
from right_front_array import DEST, OUT
from shape_plots import plt

ANGLES = np.array([0, 45, 90, 180])
CHANNELS = [i for i in range(1,13) if i != 8]


def center(x):
    return x - np.median(x, axis=1, keepdims=True)


def score(x, y, train, test):
    names = np.unique(y[train])
    templates = np.stack([np.median(x[train & (y == a)], axis=0) for a in names])
    return names[cdist(x[test], templates).argmin(axis=1)]


def loo(x, y):
    return np.array([score(x,y,np.arange(len(y))!=i,np.arange(len(y))==i)[0] for i in range(len(y))])


def acquire(ff, primary):
    out = []
    for r in ff.itertuples():
        with np.load(DEST/"cache"/f"{r.tag}.npz") as z:
            rms=z["rms"]*1000
        t=np.arange(len(rms))/10
        slots=NOMINAL[:2]
        if primary and r.reference=="CH8_DC":
            slots=((max(.6,r.edge1-2.8),r.edge1-.65),(r.edge1+.65,r.edge2-.65))
        use=[(t>=a-1e-9)&(t+.1<=b+1e-9) for a,b in slots]
        out.append([np.quantile(rms[m],.9,axis=0) for m in use])
    return np.asarray(out)


def main():
    ff=pd.read_csv(OUT/"per_record.csv",dtype={"tag":str}).sort_values(["distance","beta","tag"])
    pre,mid=acquire(ff,True).transpose(1,0,2)
    p0,m0=acquire(ff,False).transpose(1,0,2)
    gain=20*np.log10(mid/pre)
    near=((ff.distance==1.6)&~ff.blank).to_numpy()
    y=ff.beta.to_numpy()[near]
    idx=np.array(CHANNELS)-1
    x=center(gain[near][:,idx])
    background=center(20*np.log10(pre[near][:,idx]))
    rep=ff[near].groupby("beta").cumcount().to_numpy()
    out=ff[near][["tag","beta"]].copy()
    variants = {"array4":(x,y),
                "ch4_10_12":(gain[near][:, [3,9,11]],y),
                "no_ch12":(center(gain[near][:,[i-1 for i in CHANNELS if i!=12]]),y),
                "pre_only":(background,y),
                "nominal_timing":(center(20*np.log10(m0[near][:,idx]/p0[near][:,idx])),y)}
    for name,(f,yy) in variants.items():
        pred=loo(f,yy)
        a=rep<2
        early,late=score(f,yy,~a,a),score(f,yy,a,~a)
        print(name, (pred==yy).sum(), "early",sum(early==yy[a]),"late",sum(late==yy[~a]))
        print(pd.crosstab(yy,pred).to_string())
        out[name]=pred
    ff=ff.assign(n_ch_3db=(gain[:,idx]>=3).sum(1),n_ch_1v=(mid[:,idx]>=1000).sum(1),
                 max_p90_mV=mid[:,idx].max(1),median_gain_db_rms=np.median(gain[:,idx],axis=1))
    templ=np.stack([np.median(x[y==a],axis=0) for a in ANGLES])
    d=cdist(center(gain[:,idx]),templ)/np.sqrt(len(idx))
    ff["nearest_beta"]=ANGLES[d.argmin(1)]
    ff["profile_distance_db"]=d.min(1)
    ff.to_csv(OUT/"rms_array_all_records.csv",index=False,encoding="utf-8-sig")
    out.to_csv(OUT/"rms_array_angle_predictions.csv",index=False,encoding="utf-8-sig")
    print(ff.groupby(["distance","beta","blank"])[["n_ch_3db","n_ch_1v","max_p90_mV","median_gain_db_rms"]].agg(["min","median","max"]).round(2).to_string())
    print(ff[~near].groupby(["distance","beta","blank"]).nearest_beta.value_counts().to_string())
    for a in ANGLES:
        print("P90 range",a,np.column_stack([mid[near][y==a][:,[3,9,11]].min(0),mid[near][y==a][:,[3,9,11]].max(0)]).round(1))
    fig,axes=plt.subplots(1,3,figsize=(10.4,3.65),layout="constrained")
    for ax,(col,title) in zip(axes,[("array4","11 通道 · 相对 RMS 增幅"),("ch4_10_12","仅 CH4、CH10、CH12"),("pre_only","对照 · 只看激励前 RMS")]):
        yy=variants[col][1]
        labels=np.unique(yy)
        mat=np.array([[np.sum((yy==a)&(out[col].to_numpy()==b)) for b in labels] for a in labels])
        names=[f"{a}°" for a in labels]
        ax.imshow(mat,cmap="Reds",vmin=0,vmax=5)
        ax.grid(False)
        ax.set(xticks=range(len(names)),xticklabels=names,yticks=range(len(names)),yticklabels=names,
               xlabel="预测",ylabel="目录标签",title=f"{title}\n{mat.trace()}/20")
        for i,j in np.ndindex(mat.shape):
            ax.text(j,i,str(mat[i,j]),ha="center",va="center",color="white" if mat[i,j]>3 else "black")
    fig.suptitle("TC2 16 V、1.6 m | 逐文件留一（同批，不是独立测角验证）")
    fig.savefig(OUT/"rms_array_confusion.png",dpi=170)
    plt.close(fig)


if __name__=="__main__":
    main()
