"""Worked repeatability sheet: matched-length blocks, one value per acquisition."""
from pathlib import Path
import numpy as np
import pandas as pd
from matplotlib import use
use("Agg")
from matplotlib import pyplot as plt
from nptdms import TdmsFile

RAW = Path("D:/Lab/raw/水下信号探测/水桶多通道测试数据/TC2/水桶东北角-TC2/空白背景")
OUT = Path(__file__).resolve().parents[1] / "analysis/repeatability_20261123"


def seconds(path):
    chunks = []
    with TdmsFile.open(path) as f:
        g, = f.groups()
        refs = g.channels()
        assert len(refs) == 12 and all(np.isclose(c.properties["wf_increment"], 1/400000,
            rtol=1e-8, atol=0) and c.properties["unit_string"] == "Volts" for c in refs)
        assert not f.file_status.incomplete_final_segment
        carry = np.empty((12, 0))
        seen = 0
        for part in f.data_chunks():
            cs = part[g.name].channels()
            assert all(c.offset == seen and c.name == r.name for c,r in zip(cs,refs))
            seen += len(cs[0])
            x = np.concatenate((carry, np.stack([c[:] for c in cs])),axis=1)
            k = x.shape[1]//400
            carry = x[:,k*400:].copy()
            if k:
                chunks.append(x[:,:k*400].reshape(12,k,400).std(2))
        assert all(len(c)==seen for c in refs)
    ms = np.concatenate(chunks,axis=1)*1000
    assert np.isfinite(ms).all()
    n = ms.shape[1]//1000
    return np.median(ms[:,:n*1000].reshape(12,n,1000),axis=2).T


def plot(ch, v, obs, spread, tags, name):
    x=np.arange(len(ch)); idx=np.array(ch)-1
    fig,axes=plt.subplots(3,1,figsize=(9.4,8.6),layout="constrained")
    center=v.mean(0)
    for j,label in enumerate(tags):
        axes[0].scatter(x+(j-2)*.10,1000*(v[j,idx]-center[idx]),s=27,label=label)
    axes[0].axhline(0,color="gray",lw=.8)
    axes[0].legend(ncol=5,fontsize=8)
    axes[0].set(title="A   One dot per acquisition (relative to each channel's five-file mean)",ylabel="Deviation (µV)")
    axes[1].scatter(x,spread[idx],color="#14665f",s=34)
    axes[1].set(title="B   Between-acquisition standard deviation of the file indicator",ylabel="Repeatability SD (µV)",ylim=(0,None))
    im=axes[2].imshow(obs[:,idx].T,origin="upper",aspect="auto",cmap="viridis",vmin=0,interpolation="nearest")
    axes[2].set(xlabel="Second from acquisition start (1 = 0–1 s)",title="C   Between-acquisition SD at each aligned second (five files, not five windows)")
    axes[2].set_xticks(range(len(obs)),range(1,len(obs)+1))
    axes[2].set_yticks(x,[f"CH{i}" for i in ch]);fig.colorbar(im,ax=axes[2],label="SD (µV)")
    for ax in axes[:2]:
        ax.set_xlim(-.55,len(x)-.45);ax.set_xticks(x,[f"CH{i}" for i in ch]);ax.grid(axis="y",alpha=.2)
    fig.suptitle("TC2 | NE blank | 2026-11-10 | 5 acquisitions | no acceptance limit specified")
    fig.savefig(OUT/name,dpi=160);plt.close(fig)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    files=sorted(RAW.glob("*.tdms"))
    assert len(files)==5
    seq=[seconds(p) for p in files]; common=min(map(len,seq))
    arr=np.stack([s[:common] for s in seq])
    value=np.median(arr,axis=1)
    sd=value.std(0,ddof=1)*1000
    secsd=arr.std(0,ddof=1)*1000
    names=[f"CH{i}" for i in range(1,13)]
    pd.DataFrame(value,index=[p.name for p in files],columns=names).to_csv(OUT/"file_indicator_mv.csv",index_label="file")
    pd.DataFrame(dict(channel=names,mean_mv=value.mean(0),repeat_sd_uv=sd)).to_csv(OUT/"repeatability.csv",index=False)
    pd.DataFrame(secsd,columns=names).to_csv(OUT/"aligned_second_sd_uv.csv",index_label="window_start_s")
    tags=[p.stem[8:10]+":"+p.stem[10:12]+":"+p.stem[12:14] for p in files]
    plot([1,2,3,4,5,6,7,9,10,12],value,secsd,sd,tags,"ordinary.png")
    plot([8,11],value,secsd,sd,tags,"diagnostic.png")
