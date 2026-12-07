"""File and cycle comparisons for the updated 16 V source-meter rotation."""
import re

import numpy as np
import pandas as pd

from shape_plots import plt
from smu_aperture_sea16 import ROOT, OUT, MANUAL_MS, read_record


def rebin(t, x):
    k, inv = np.unique(np.floor(t/.2).astype(int), return_inverse=True)
    count = np.bincount(inv)
    use = count >= max(1,np.median(count)*.75)
    return (k[use]+.5)*.2,(np.bincount(inv,weights=x)/count)[use]


def fit(t,x):
    best = None
    for phase in np.arange(0,10,.2):
        pos = (t-phase)%10
        a,b = (pos>.6)&(pos<4.4),(pos>5.6)&(pos<9.4)
        if min(a.sum(),b.sum()) < 10:
            continue
        diff = np.median(x[a])-np.median(x[b])
        if best is None or abs(diff)>abs(best[0]):
            best=diff,phase
    return best


def cycles(t,x,phase):
    pos = (t-phase)%10
    k = np.floor((t-phase)/10).astype(int)
    out=[]
    for i in np.unique(k):
        a,b = (k==i)&(pos>.6)&(pos<4.4),(k==i)&(pos>5.6)&(pos<9.4)
        if min(a.sum(),b.sum())>=10:
            out.append((i,np.median(x[a])-np.median(x[b])))
    return out


def main():
    rows,cy,traces = [],[],[]
    for p in sorted(ROOT.rglob("*.csv")):
        path=p.relative_to(ROOT).as_posix()
        angle=int(re.search(r"\d+",p.parent.parent.name).group())
        blank="背景" in p.parent.name
        t,x,_,qc=read_record(p)
        assert qc["monotonic_time"] and qc["sequential_point_within_repeat"]
        tb,xb=rebin(t,x)
        config=6 if p.stem=="0006" else MANUAL_MS.get(p.stem,200)
        dt=qc["dt_median_ms"]
        matched=config-.1<=dt<=config+3
        fitted=fit(tb,xb)
        diff,phase=fitted if fitted else (np.nan,np.nan)
        parts=cycles(tb,xb,phase) if fitted else []
        learn=fit(tb[tb<20],xb[tb<20])
        held=[]
        if learn:
            diff_early,phase_early=learn
            held=cycles(tb[tb>=20],xb[tb>=20],phase_early)
            for k,v in held:
                cy.append(dict(path=path,test="held_time",cycle=k,signed_pA=v*1000,
                               sign_matches_learn=bool(v*diff_early>0)))
        for k,v in parts:
            cy.append(dict(path=path,test="full_fit",cycle=k,signed_pA=v*1000,
                           sign_matches_learn=bool(v*diff>0)))
        rows.append(dict(path=path,beta=angle,file=p.name,blank=blank,nominal_ms=config,
                         dt_ms=dt,timing_matches=matched,span_s=t[-1],raw_sd_pA=np.std(x)*1000,
                         smooth_sd_pA=np.std(xb)*1000,phase_s=phase,platform_pA=abs(diff)*1000,
                         cycles=len(parts),held_cycles=len(held),
                         held_same_sign=sum(v*learn[0]>0 for _,v in held),
                         held_median_pA=np.median([v*np.sign(learn[0])*1000 for _,v in held]) if held else np.nan))
        traces.append((rows[-1],tb,xb))
    OUT.mkdir(exist_ok=True)
    df=pd.DataFrame(rows)
    df.to_csv(OUT/"full_angle_files.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(cy).to_csv(OUT/"full_angle_cycles.csv",index=False,encoding="utf-8-sig")
    use=df[(df.nominal_ms.isin([6,200]))|~df.timing_matches]
    print(use.sort_values(["beta","nominal_ms","blank"]).round(2).to_string(index=False))
    fig,axes=plt.subplots(4,2,figsize=(12.6,10),sharey=True,sharex=True,layout="constrained")
    for ax,angle in zip(axes.flat,sorted(df.beta.unique())):
        for m,t,x in traces:
            if m["beta"]!=angle or not (199<m["dt_ms"]<203):
                continue
            baseline=np.median(x[t<1])
            color="#266981" if m["blank"] else "#ad4039"
            label=("空白" if m["blank"] else "16 V")+("（设定待核）" if not m["timing_matches"] else "")
            ax.plot(t,(x-baseline)*1000,color=color,lw=.9,label=label)
        ax.set_title(f"β = {angle}°")
        labels=dict(zip(*ax.get_legend_handles_labels()[::-1]))
        if labels:
            ax.legend(labels.values(),labels.keys(),loc="upper right",fontsize=8)
    fig.supxlabel("文件内时间 (s)；记录各自从 t=0 开始，不表示同步。")
    fig.supylabel("相对本记录首秒中位数的电流 (pA)")
    fig.suptitle("16 V、1.6 m | 八角度源表长间隔电流对照（共用纵轴）")
    fig.savefig(OUT/"full_angle_smu_time.png",dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    main()
