"""Evaluate RMS angle patterns within 11/30 and transfer from 11/25."""
import json

import numpy as np
import pandas as pd

from haishi_20261125_battery_compare import NOMINAL, fit_ch8_dc
from right_front_rms_array_results import center, score, loo, acquire
from right_front_array import OUT as PREVIOUS
from sea_angle_20261130_extract import OUT
from shape_plots import plt

CH = np.arange(12)
OTHER = CH!=7


def windows(t, bounds):
    a,b=bounds
    return (t-.05>=a-1e-9)&(t+.05<=b+1e-9)


def features():
    inventory=pd.read_csv(OUT/"inventory_qc.csv",keep_default_na=False)
    print("QC failures",inventory[inventory.error!=""][["tag","error"]].to_dict("records"))
    rows=[]
    for row in inventory[inventory.error==""].itertuples():
        with np.load(OUT/"cache"/(row.tag+".npz")) as z:
            rms,dc=z["rms"],z["dc"]
        t=(np.arange(len(dc))+.5)/10
        ref=fit_ch8_dc(t,dc[:,7]) if row.device=="TC2" else None
        flags=np.asarray([q["longest_equal_points"]>=40000 for q in json.loads(row.qc)])
        for mode,slots in (("fixed",NOMINAL),("aligned",ref[3] if ref else NOMINAL)):
            pre,mid,post=[np.quantile(rms[windows(t,s)],.9,axis=0) for s in slots]
            for i in CH:
                rows.append(dict(tag=row.tag,device=row.device,distance=row.distance,beta=row.beta,
                                 blank=row.blank,mode=mode,ch=i+1,pre=pre[i],mid=mid[i],post=post[i],
                                 db=20*np.log10(max(mid[i],1e-12)/max(pre[i],1e-12)),
                                 db_both=20*np.log10(max(mid[i],1e-12)/max(pre[i],post[i],1e-12)),
                                 edge=ref is not None,flag=flags[i],median_dc=np.median(dc[:,i])))
    df=pd.DataFrame(rows)
    df["beta"]=pd.to_numeric(df.beta,errors="coerce")
    df.to_csv(OUT/"per_file_channel.csv",index=False,encoding="utf-8-sig")
    return df


def pivot(df,col):
    return df.pivot(index="tag",columns="ch",values=col).sort_index().to_numpy()


def plot_panel(ax, mat, cmap, title, xlabel, labels, upper):
    im=ax.imshow(mat,aspect="auto",cmap=cmap,vmin=0,vmax=upper)
    ax.grid(False)
    ax.set(xticks=np.arange(len(xlabel)),xticklabels=xlabel,
           yticks=np.arange(len(labels)),yticklabels=[f"{a}°" for a in labels],title=title)
    for i,j in np.ndindex(mat.shape):
        v=mat[i,j]
        s=f"{v:.1f}" if np.issubdtype(mat.dtype,np.floating) else str(v)
        ax.text(j,i,s,ha="center",va="center",fontsize=8,color="white" if v>.62*upper else "#312326")
    return im


def main():
    df=features()
    near=df[(df.distance==1.6)&~df.blank]
    primary=df[df["mode"]=="fixed"]
    act=primary.assign(beta=primary.beta.fillna(-1)).pivot(index=["tag","device","distance","beta","blank"],columns="ch",values="db")
    use=[int(c) for c in act.columns if c!=8 and not primary[(primary.ch==c)].flag.any()]
    print("used",use,"flat flags",primary[primary.flag][["tag","device","ch"]].to_dict("records"))
    gate=act[use].ge(3).sum(axis=1).rename("channels_ge_3db").reset_index()
    gate.to_csv(OUT/"array_gate.csv",index=False,encoding="utf-8-sig")
    print("gates",gate.groupby(["device","distance","blank"]).channels_ge_3db.agg(["min","median","max",lambda x:sum(x>=3)]))
    fig,axs=plt.subplots(2,3,figsize=(15.2,8.4),layout="constrained")
    results=[]
    for k,(dev,g) in enumerate(near.groupby("device")):
        fixed=g[g["mode"]=="fixed"]
        print(dev,"edges",fixed.groupby("beta").edge.sum()/12)
        tags=fixed.drop_duplicates("tag").sort_values("tag")
        y=tags.beta.astype(int).to_numpy()
        labels=np.unique(y)
        rep=tags.groupby("beta").cumcount().to_numpy()<2
        keep=np.array(use)-1
        db=pivot(fixed,"db")
        tests={"response":center(db[:,keep]),"pre":center(20*np.log10(np.maximum(pivot(fixed,"pre")[:,keep],1e-12))),
               "aligned":center(pivot(g[g["mode"]=="aligned"],"db")[:,keep]),
               "both_sides":center(pivot(fixed,"db_both")[:,keep])}
        for variant,x in tests.items():
            pred=loo(x,y)
            early=score(x,y,~rep,rep)
            late=score(x,y,rep,~rep)
            print(dev,variant,sum(pred==y),sum(early==y[rep]),sum(late==y[~rep]),"within45",
                  sum(np.minimum(abs(pred-y),360-abs(pred-y))<=45))
            results.extend(dict(device=dev,test=variant,tag=tag,beta=a,pred=b)
                           for tag,a,b in zip(tags.tag,y,pred))
            if variant in ("response","pre"):
                ax=axs[k,1 if variant=="response" else 2]
                cm=np.array([[sum((y==a)&(pred==b)) for b in labels] for a in labels])
                plot_panel(ax,cm,"Reds",f"{dev} | {variant} | {sum(pred==y)}/40",labels,labels,5)
                ax.set(xlabel="预测角度",ylabel="标注角度")
        response=fixed.groupby(["beta","ch"]).db.median().unstack()
        im=plot_panel(axs[k,0],response.to_numpy(),"Reds",f"{dev} | RMS 增幅 (dB)",
                      [str(c) for c in response.columns],labels,45 if dev=="TC1" else 24)
        axs[k,0].set(xlabel="通道（CH）",ylabel="标注角度")
        fig.colorbar(im,ax=axs[k,0],shrink=.68)
        print(dev,"profiles",response.round(1).to_string())
        if dev=="TC2":
            prev=pd.read_csv(PREVIOUS/"per_record.csv",dtype={"tag":str})
            prev=prev[(prev.distance==1.6)&~prev.blank]
            a,b=acquire(prev,False).transpose(1,0,2)
            xx=center(20*np.log10(b[:,keep]/a[:,keep]))
            p=prev.beta.to_numpy()
            q=np.isin(y,p)
            for name,train_x,train_y,test_x,test_y,test_tags in (
                ("25_to_30",xx,p,tests["response"][q],y[q],tags.tag.to_numpy()[q]),
                ("30_to_25",tests["response"][q],y[q],xx,p,prev.tag)):
                pred=score(np.r_[train_x,test_x],np.r_[train_y,test_y],
                           np.arange(len(train_x)+len(test_x))<len(train_x),
                           np.arange(len(train_x)+len(test_x))>=len(train_x))
                print(name,pd.crosstab(test_y,pred).to_string())
                results.extend(dict(device=dev,test=name,tag=tag,beta=a,pred=b)
                               for tag,a,b in zip(test_tags,test_y,pred))
    pd.DataFrame(results).to_csv(OUT/"predictions.csv",index=False,encoding="utf-8-sig")
    near.groupby(["device","mode","beta","ch"])[["pre","mid","db"]].median().to_csv(
        OUT/"angle_profiles.csv",encoding="utf-8-sig")
    fig.suptitle("11 月 30 日 | 16 V、1.6 m | RMS 阵列模式与同批逐文件留一")
    fig.savefig(OUT/"angle_array_overview.png",dpi=170)
    plt.close(fig)


if __name__=="__main__":
    main()
