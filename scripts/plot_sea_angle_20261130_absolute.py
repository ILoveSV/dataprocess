"""Plot absolute angle-wise window mean voltage and broadband window RMS."""
import numpy as np
import pandas as pd
from matplotlib.colors import LogNorm, Normalize

from haishi_20261125_battery_compare import NOMINAL
from sea_angle_20261130_extract import OUT
from shape_plots import plt


def main():
    inv=pd.read_csv(OUT/"inventory_qc.csv")
    inv=inv[(inv.distance==1.6)&~inv.blank&inv.error.isna()]
    assert inv.groupby(["device","beta"]).size().eq(5).all() and len(inv)==80
    records=[]
    lo,hi=NOMINAL[1]
    for r in inv.itertuples():
        with np.load(OUT/"cache"/(r.tag+".npz")) as z:
            dc,rms=z["dc"],z["rms"]
        t=np.arange(len(dc))/10
        select=(t>=lo-1e-9)&(t+.1<=hi+1e-9)
        assert select.sum()==22
        for ch,(m,q) in enumerate(zip(dc[select].mean(0)/1000,np.quantile(rms[select],.9,axis=0)),1):
            records.append(dict(tag=r.tag,device=r.device,beta=int(r.beta),ch=ch,mean_V=m,rms_p90_mV=q))
    df=pd.DataFrame(records)
    stats=df.groupby(["device","beta","ch"])[["mean_V","rms_p90_mV"]].median()
    stats.to_csv(OUT/"absolute_window_metrics_by_angle.csv",encoding="utf-8-sig")
    df.to_csv(OUT/"absolute_window_metrics_by_file.csv",index=False,encoding="utf-8-sig")
    fig,axes=plt.subplots(2,2,figsize=(18,9),layout="constrained")
    for i,(device,loc) in enumerate((("TC1","左前方"),("TC2","右上角"))):
        for j,(metric,title,norm,cmap) in enumerate([
            ("mean_V","0.1 s 窗均值 (V)",Normalize(vmin=-.1,vmax=5.2),"YlGnBu"),
            ("rms_p90_mV","0.1 s 窗内去均值 RMS (mV)",LogNorm(vmin=3,vmax=4000),"Reds"),
        ]):
            ax=axes[i,j]
            g=stats.loc[device,metric].unstack()
            a=g.to_numpy()
            im=ax.imshow(a,norm=norm,cmap=cmap,aspect="auto")
            ax.grid(False)
            ax.set(title=f"{device} {loc}  |  {title}",ylabel="目录角度 β",
                   xticks=range(12),xticklabels=[f"CH{c}" for c in g.columns],
                   yticks=range(8),yticklabels=[f"{b}°" for b in g.index])
            for y,x in np.ndindex(a.shape):
                v=a[y,x]
                s=(f"{v:.4f}" if j==0 else f"{v:.1f}" if v<100 else f"{v:,.0f}")
                ax.text(x,y,s,ha="center",va="center",fontsize=8.6,
                        color="white" if norm(v)>.68 else "#242424")
            fig.colorbar(im,ax=ax,shrink=.82,label="V" if j==0 else "mV（对数色标）")
    fig.suptitle("11 月 30 日 | 16 V、1.6 m | 八角度绝对电压热图",fontsize=17)
    fig.supxlabel("固定文件内 5.5–7.7 s；逐文件取窗口电压的平均值或窗内 RMS 的 P90，再对每角度 5 条记录取中位数。")
    fig.savefig(OUT/"angle_absolute_window_heatmaps.png",dpi=165)
    plt.close(fig)
    print(stats.loc[[("TC1",135,12),("TC1",180,12),("TC1",180,4),("TC2",225,1)]])


if __name__=="__main__":
    main()
