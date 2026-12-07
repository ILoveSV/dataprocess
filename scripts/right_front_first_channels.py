"""Separate voltage synchrony, RMS co-variation, and between-file response."""
from itertools import combinations

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.stats import spearmanr

from lab_raw_paths import resolve_raw_file
from right_front_array import DEST, OUT
from shape_plots import plt

PAIRS = list(combinations(range(4), 2))


def main():
    ff = pd.read_csv(OUT / "per_record.csv", dtype={"tag": str})
    ff = ff[(ff.distance == 1.6) & ~ff.blank]
    rows, examples = [], {}
    for r in ff.itertuples():
        with np.load(DEST / "cache" / f"{r.tag}.npz") as z:
            rms, dc = (z[k][:, :4] for k in ("rms", "dc"))
        t = np.arange(len(rms)) * .1
        pre = (t >= max(.6, r.edge1-2.8)-1e-9) & (t+.1 <= r.edge1-.65+1e-9)
        mid = np.flatnonzero((t >= r.edge1+.65-1e-9) & (t+.1 <= r.edge2-.65+1e-9))
        assert len(mid) == r.n_middle and np.all(np.diff(mid)==1)
        with TdmsFile.open(resolve_raw_file(r.source)) as td:
            cs = td.groups()[0].channels()[:4]
            n = round(.1/cs[0].properties["wf_increment"])
            raw = np.stack([c[mid[0]*n:(mid[-1]+1)*n].reshape(-1,n) for c in cs])
        np.testing.assert_allclose(raw.std(-1).T, rms[mid], atol=1e-9)
        d = raw - raw.mean(-1, keepdims=True)
        threshold = np.maximum(.1, np.quantile(rms[pre],.9,axis=0)*3)
        for a,b in PAIRS:
            p = np.sum(d[a]*d[b],axis=-1)/(n*rms[mid,a]*rms[mid,b])
            strong = (rms[mid,a]>threshold[a]) & (rms[mid,b]>threshold[b])
            raw_mid = np.median(p)
            rows.append(dict(tag=r.tag,beta=r.beta,pair=f"{a+1}-{b+1}",
                             rms_rho=spearmanr(rms[mid,a],rms[mid,b]).statistic,
                             mean_rho=spearmanr(dc[mid,a],dc[mid,b]).statistic,
                             raw_median_r=raw_mid,
                             both_strong=int(strong.sum()),
                             raw_strong_r=np.median(p[strong]) if strong.any() else np.nan,
                             negative_strong=int((p[strong]<0).sum()),
                             p90_a=np.quantile(rms[mid,a],.9),p90_b=np.quantile(rms[mid,b],.9)))
            if (a,b)==(0,1) and strong.any():
                ix=np.argmax(np.minimum(rms[mid,a],rms[mid,b]))
                mag=min(rms[mid[ix],a],rms[mid[ix],b])
                if r.beta not in examples or mag>examples[r.beta][0]:
                    examples[r.beta]=(mag,r.tag,raw[:2,ix],p[ix],mid[ix],t+.05,rms[:,:2])
    df=pd.DataFrame(rows)
    df.to_csv(OUT/"first_channels_rms_correlations.csv",index=False,encoding="utf-8-sig")
    metrics=["rms_rho","mean_rho","raw_median_r","raw_strong_r","both_strong","negative_strong"]
    print(df.groupby(["beta","pair"])[metrics].median().round(3).to_string())
    print(df[df.pair=="1-2"].round(3).to_string(index=False))
    print("CH1/2 across-file P90:",spearmanr(df[df.pair=="1-2"].p90_a,df[df.pair=="1-2"].p90_b))
    fig,axes=plt.subplots(2,len(examples),figsize=(13.2,6.1),sharey="row",layout="constrained")
    for k,(beta,(_,tag,v,p,j,t,rms)) in enumerate(sorted(examples.items())):
        for i,color in enumerate(["#176986","#a53d3b"]):
            axes[0,k].plot(t,rms[:,i]*1000,color=color,label=f"CH{i+1}",lw=.9)
            axes[1,k].plot(np.arange(v.shape[1])*100/v.shape[1],v[i],color=color,label=f"CH{i+1}",lw=.55,alpha=.76)
        axes[0,k].axvspan(j*.1,(j+1)*.1,color="#8c6945",alpha=.3)
        axes[0,k].set(title=f"β={beta}° | {tag[-6:]}",xlabel="文件内时间 (s)",yscale="log")
        axes[1,k].set(title=f"阴影对应原始窗 | Pearson r={p:+.2f}",xlabel="窗内时间 (ms)")
    axes[0,0].set_ylabel("0.1 s 窗内 RMS (mV)")
    axes[1,0].set_ylabel("原始电压 (V)")
    axes[0,0].legend()
    fig.suptitle("TC2 16 V、1.6 m | CH1 与 CH2 的幅度共变和原始波形")
    fig.savefig(OUT/"ch1_ch2_rms_and_raw.png",dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    main()
