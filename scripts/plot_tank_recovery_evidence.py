"""Show the held-out tank waveform and the limits of the fast recovery model."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from validate_output_model import DEST, FS, recover


def main():
    r,t,ex,ix,w,e = recover()
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(1,3,figsize=(13.8,4.1),layout="constrained")
    j=e.index[e.ch.eq(2)][0]
    y=w[j]/w[j,ix==0][0]
    ax[0].plot(t,ex[2]["exp"],"--",color="#b36b32",label="指数预测",lw=2)
    ax[0].plot(t,ex[2]["ramp"],"-",color="#008371",label="斜坡预测",lw=2.5)
    ax[0].plot(ix/FS*1e6,y,"o",color="#262626",ms=4,label="留出实测点")
    ax[0].set(title="① 用另外 7 次预测第 1 次 · CH2",xlim=(-8,61))
    for j in e.index[e.ch.eq(2)]:
        ax[1].plot(ix/FS*1e6,w[j],color="#236b91",lw=1.35,alpha=.58)
    ax[1].set(title="② 8 次实测叠加 · CH2",xlim=(-8,61))
    for n,color in [(2,"#236b91"),(7,"#b16734"),(9,"#805591")]:
        waves=w[e.ch.eq(n)]
        u=ix/FS*1e6
        ax[2].plot(u,np.median(waves,axis=0),color=color,lw=2,label=f"CH{n}")
        ax[2].fill_between(u,*np.quantile(waves,[.25,.75],axis=0),color=color,alpha=.12,lw=0)
    ax[2].set(title="③ 快回升与长尾 · 实测中位曲线",xlim=(-8,140))
    for a in ax:
        a.axhline(0,color=".6",lw=.7)
        a.set(xlabel="距最大跳变的时间 (µs)",ylim=(-.12,1.08))
        a.grid(alpha=.16)
    ax[0].set_ylabel("归一化瞬态幅值")
    ax[0].legend(fontsize=8,loc="upper right")
    ax[2].legend(fontsize=8,loc="upper right")
    fig.suptitle("水塔 · TC1 盐水 15 kV · 强瞬态的回升形状",fontsize=15)
    DEST.mkdir(parents=True,exist_ok=True)
    fig.savefig(DEST/"tank_recovery_evidence.png",dpi=170)
    print((100*r[r.ch.eq(2)][["ramp_early","exp_early"]].median()).round(2).to_string())


if __name__=="__main__":
    main()
