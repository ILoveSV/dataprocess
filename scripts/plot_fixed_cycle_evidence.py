"""Plot record-level holdout evidence for the fixed intrinsic cycle model."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from inspect_raw_excursions import ROOT


def main():
    dst = ROOT/"analysis/response_dynamics_20261201"
    x = pd.read_csv(dst/"ladder.csv")
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axes=plt.subplots(1,2,figsize=(11,4.3),sharey=True,layout="constrained")
    cols=["M0","M1","M2","M3","M4"]
    for ax,ch in zip(axes,("CH12","CH9")):
        d=x[x.ch.eq(ch)&x.state.ne("blank")]
        for state,thr,label,color in [
            ("pre",float("inf"),"激励前","#486b86"),
            ("mid",float("inf"),"激励中：未隔离","#a55b3f"),
            ("mid",.1,"激励中：隔离扰动","#16745e"),
        ]:
            a=d[d.state.eq(state)&d.threshold.eq(thr)]
            by=a.groupby("file")[cols].median()*100
            for _,r in by.iterrows():
                ax.plot(range(5),r,color=color,alpha=.12,lw=.9)
            ax.plot(range(5),by.median(),".-",lw=2,ms=8,color=color,
                    label=f"{label}（{len(a)} 窗）")
        ax.axhline(0,color=".5",lw=.6)
        ax.set(xticks=range(5),xticklabels=["原模板","+工作点","+幅值","+相位","可变波形"],
               title=f"海试 {'TC1' if ch=='CH12' else 'TC2'} {ch}")
        ax.legend(fontsize=8,loc="center left")
        ax.grid(axis="y",alpha=.16)
    axes[0].set_ylabel("留出方差解释率 (%)")
    fig.savefig(dst/"fixed_cycle_holdout_evidence.png",dpi=170)


if __name__=="__main__":
    main()
