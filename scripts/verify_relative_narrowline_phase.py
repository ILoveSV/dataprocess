"""Paired CH12-minus-CH6 phase audit with neighboring spectral controls."""
import argparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from fit_narrowline_envelope import OUT, sea


def wrap(x):
    return (x+180)%360-180


def extract():
    d=sea(with_neighbors=True)
    fields=["phase_deg","snr_before_db","snr_after_db"]
    p=d.pivot(index=["file","anchor"],columns=["kind","ch"],values=fields).dropna()
    x=pd.DataFrame(index=p.index)
    for k in ("control","event"):
        x[k+"_ch12"]=p["phase_deg",k,12]
        x[k+"_ch6"]=p["phase_deg",k,6]
        x[k+"_rel"]=wrap(x[k+"_ch12"]-x[k+"_ch6"])
        x[k+"_snr"]=p.loc[:,[(s,k,c) for s in fields[1:] for c in (6,12)]].min(axis=1)
    x["min_snr"]=x[["control_snr","event_snr"]].min(axis=1)
    x["max_imbalance"]=np.max(np.abs(
        np.column_stack([p[s,"event",c]-p[s,"control",c] for s in fields[1:] for c in (6,12)])),axis=1)
    x.to_csv(OUT/"relative_narrowline_phase.csv",encoding="utf-8-sig")
    return x


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--cached",action="store_true")
    args=parser.parse_args()
    x=(pd.read_csv(OUT/"relative_narrowline_phase.csv",index_col=["file","anchor"])
       if args.cached else extract())
    c=["control_rel","event_rel","control_ch12","event_ch12","control_ch6","event_ch6"]
    groups=[("全部配对",x)]+[(f"均 ≥ {s} dB",x[x.min_snr>=s]) for s in (3,6,9,12)]
    groups.append(("均 ≥ 6 dB 且相差 ≤ 6 dB",x[(x.min_snr>=6)&(x.max_imbalance<=6)]))
    print(pd.DataFrame([dict(filter=n,n=len(a),**a[c].abs().median().to_dict()) for n,a in groups]).round(2).to_string(index=False))
    a=groups[1][1]
    print("3 dB grouped")
    print(a.groupby("file")[c].agg(["size",lambda s:abs(s).median()]).round(2).to_string())
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(1,2,figsize=(11.8,4.2),layout="constrained")
    for lab,q in groups[:3]:
        v=q[["control_rel","event_rel"]].abs().median().to_numpy()
        ax[0].plot([0,1],v,"o-",label=f"{lab} · {len(q)} 对")
    ax[0].set(title="同一配对改变信噪门槛",xticks=[0,1],xticklabels=["无事件对照","跨强事件"],
              ylabel="|CH12 − CH6| 相位变化中位数 (°)")
    ax[0].legend(fontsize=8)
    for i,(file,g) in enumerate(a.groupby("file")):
        ax[1].plot([0,1],g[["control_rel","event_rel"]].abs().median(),"o-",
                   label=f"记录 {i+1} · {len(g)} 对")
    ax[1].set(title="至少 3 dB：逐条记录",xticks=[0,1],xticklabels=["无事件对照","跨强事件"],
              ylabel="相对相位变化中位数 (°)")
    ax[1].legend(fontsize=8)
    for z in ax:
        z.grid(alpha=.15)
    fig.savefig(OUT/"relative_narrowline_phase.png",dpi=160)


if __name__=="__main__":
    main()
