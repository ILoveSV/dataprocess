"""Analyze aperture-like acquisition settings in the 16 V SMU campaign."""
from pathlib import Path

import numpy as np
import pandas as pd

from lab_raw_paths import SEA_RAW
from shape_plots import plt
from smu_feature_study import read_record

ROOT = SEA_RAW/"2026-11-30_全角度扫描"/"源表"/"TC1"
OUT = Path(__file__).resolve().parents[1]/"analysis"/"smu_aperture_sea16_20261130"
MANUAL_MS = {"manual":12, "manual0001":1, "manual0003":3, "manual0006":6,
             "manual0012":12, "manual0024":24, "manul0024":24,
             "manual0048":48, "manual01":100, "manual05":500}


def main():
    OUT.mkdir(exist_ok=True)
    rows, traces = [], []
    for p in sorted(ROOT.rglob("*.csv")):
        t, x, _, qc = read_record(p)
        # read_record returns current already converted to nA.
        assert qc["monotonic_time"] and qc["sequential_point_within_repeat"]
        q = np.quantile(x,[.01,.05,.5,.95,.99])
        k = np.floor(t/.2).astype(int)
        j, inv = np.unique(k,return_inverse=True)
        counts = np.bincount(inv)
        sx = np.bincount(inv,weights=x)/counts
        ok = counts >= max(1,np.median(counts)*.75)
        tb, xb = (j[ok]+.5)*.2, sx[ok]
        alt = np.nan
        if np.ptp(tb)>=18:
            effects=[]
            for phase in np.arange(0,10,.2):
                s=(tb-phase)%10
                each=[(s>lo)&(s<hi) for lo,hi in ((.6,4.4),(5.6,9.4))]
                if min(m.sum() for m in each)>=10:
                    effects.append(abs(np.median(xb[each[0]])-np.median(xb[each[1]])))
            alt=max(effects,default=np.nan)
        nominal = MANUAL_MS.get(p.stem, 200)
        dt = qc["dt_median_ms"]
        status = ("read_interval_shorter_than_aperture" if dt < nominal-.1 else
                  "read_interval_much_longer_than_aperture" if dt > nominal+3 else "compatible")
        rows.append(dict(path=p.relative_to(ROOT).as_posix(),beta=p.parent.parent.name,
                         condition=p.parent.name,file=p.name,dt_ms=qc["dt_median_ms"],
                         named_mode="LONG (10 PLC)" if p.stem.startswith("long") else "MANUAL",
                         named_aperture_ms_at_50hz=nominal,timing_check=status,
                         dt_max_ms=qc["dt_max_ms"],n=len(t),duration=t[-1],bias=qc["voltage_median_v"],
                         median_nA=q[2],sd_nA=np.std(x),p01=q[0],p99=q[-1],
                         p90_span=q[3]-q[1],avg200ms_sd=np.std(xb),scan_5s_diff=alt))
        traces.append((rows[-1],t,x,tb,xb))
    df=pd.DataFrame(rows)
    df.to_csv(OUT/"settings_and_signal.csv",index=False,encoding="utf-8-sig")
    print(df.round(4).to_string(index=False))
    refs=[z for z in traces if z[0]["beta"]=="β45" and z[0]["file"] in
          ("manual0001.csv","manual0006.csv","manual0012.csv","manual0024.csv","manul0024.csv","long.csv")
          and not (z[0]["condition"]=="背景" and z[0]["file"]=="manual0024.csv")]
    fig,axes=plt.subplots(5,2,figsize=(12,11),layout="constrained")
    for c,cond in enumerate(("背景","16v")):
        rr=sorted([z for z in refs if z[0]["condition"]==cond],key=lambda z:z[0]["dt_ms"])
        assert len(rr)==5
        for ax,(m,t,x,tb,xb) in zip(axes[:,c],rr):
            ax.plot(t,x,color="#898d90",lw=.5,alpha=.55,label="原始读数")
            ax.plot(tb,xb,color="#b63c38" if c else "#236c80",lw=1,label="0.2 s 均值")
            ax.set(title=f"{cond} | {m['file']} | Δt={m['dt_ms']:.2f} ms",ylabel="电流 (nA)")
    for ax in axes[-1]:
        ax.set_xlabel("文件内时间 (s)")
    axes[0,1].legend(loc="upper right")
    fig.suptitle("1.6 m、β=45° | 源表积分时间对照（纵轴分别自适应）")
    fig.savefig(OUT/"aperture_current_comparison.png",dpi=155)
    plt.close(fig)


if __name__=="__main__":
    main()
