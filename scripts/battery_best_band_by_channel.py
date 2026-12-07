"""Find a fixed narrowband state feature per channel; distinguish discovery and held-file tests."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft, signal, stats

from battery_20261120_stack import DEST as STACK, plt
from battery_comb_report import timing
from battery_reference_spectra import DEST as REF, FS, OUT, SIZE

DEST = OUT / "best_narrowband_by_channel"
CHANNELS = (1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12)
N_SHORT = 16
TARGET = 4223
EXCLUDE = {"150341": (43.09,43.81), "151237": (83.85,85.98)}


def shortlist(ratios):
    median = np.median(ratios,axis=0)
    agreement = (np.sign(ratios) == np.sign(median)).mean(axis=0)
    score = abs(median)*np.maximum(2*agreement-1,0)
    # A 7-bin band occupies indices center +/- 3. Exclude DC and Nyquist.
    peaks, _ = signal.find_peaks(np.r_[0,score,0],distance=14)
    peaks = peaks-1
    peaks = peaks[(peaks>=0)&(peaks<len(score))]
    order = peaks[np.argsort(-score[peaks],kind="stable")]
    centers = order[:N_SHORT]+4
    return sorted({int(i) if abs(i-TARGET)>9 else TARGET for i in centers})


def proposals(tags):
    parts = []
    for tag in tags:
        with np.load(REF/"spectral_cache"/f"{tag}.npz") as z:
            p = z["psd"][2:,np.array(CHANNELS)-1,1:-1]
        sums = np.lib.stride_tricks.sliding_window_view(p,7,axis=-1).sum(axis=-1)
        parts.append(10*np.log10(sums[0]/sums[1]))
    ratios = np.stack(parts)
    runs = {"all": np.ones(len(tags),bool), **{tag: np.array(tags)!=tag for tag in tags}}
    choices = {fold: {ch: shortlist(ratios[keep,j]) for j,ch in enumerate(CHANNELS)}
               for fold,keep in runs.items()}
    union = {ch: np.array(sorted({i for bands in choices.values() for i in bands[ch]})) for ch in CHANNELS}
    return choices, union


def read_bands(row, bins):
    with np.load(REF/"spectral_cache"/f'{row["tag"]}.npz') as z:
        path = Path(str(z["source"]))
        points = len(z["t"])
        reference = z["bandpower"][:,5,1]
        assert path.stat().st_size == z["source_bytes"]
    hann = signal.windows.hann(SIZE,sym=False)
    scale = 20/(FS * (hann@hann))
    buf = np.empty((12,0)); starts = 0
    target = {ch: np.empty((points,len(v))) for ch,v in bins.items()}
    wanted = {ch:v[:,None]+np.arange(-3,4) for ch,v in bins.items()}
    ch6 = int(np.flatnonzero(bins[6]==TARGET)[0])
    with TdmsFile.open(path) as td:
        g, = td.groups()
        assert len(g.channels())==12 and not td.file_status.incomplete_final_segment
        for chunk in td.data_chunks():
            buf = np.concatenate((buf,np.stack([c[:] for c in chunk[g.name].channels()])),axis=1)
            n = buf.shape[1]//SIZE
            for i in range(0,n,12):
                k = min(i+12,n)
                x = buf[:,i*SIZE:k*SIZE].reshape(12,k-i,SIZE)
                p = abs(fft.rfft((x-x.mean(-1,keepdims=True))*hann,axis=-1,workers=2))**2
                for ch, ind in wanted.items():
                    target[ch][starts+i:starts+k] = scale*p[ch-1][:,ind].sum(axis=-1)
            starts += n
            buf = buf[:,n*SIZE:].copy()
    assert starts==points
    np.testing.assert_allclose(target[6][:,ch6],reference,rtol=2e-10,atol=1e-24)
    n = points//2
    return (np.arange(n)+.5)/5, {ch: p[:2*n].reshape(n,2,-1).mean(1) for ch,p in target.items()}


def summarize(row,t,power,edges,cycles,bins):
    tag = row["tag"]
    specs, _, bg_pairs = timing(row,edges,cycles)
    active = [(a,b,1 if s=="down_plateau" else -1) for a,b,s in specs if s!="background"]
    pseudo = [z for a,b,c,d in bg_pairs for z in ((a,b,1),(c,d,-1))]
    for kind, periods in [("active",active),("bg",pseudo)]:
        y = np.zeros(len(t),int)
        for a,b,v in periods:
            y[(t-.1>=a-1e-8)&(t+.1<=b+1e-8)] = v
        if tag in EXCLUDE:
            a,b = EXCLUDE[tag]
            y[(t+.1>=a)&(t-.1<=b)] = 0
        use = y!=0
        s = y[use]
        span = t[use]
        down = s>0
        n1,n2 = down.sum(), (~down).sum()
        if not n1 or not n2:
            continue
        design = np.column_stack((np.ones(len(span)),span-span.mean(),s/2))
        for ch,p in power.items():
            pp = p[use]
            delta = np.linalg.lstsq(design,10*np.log10(pp),rcond=None)[0][2]
            u = (stats.rankdata(pp,axis=0)[down].sum(0)-n1*(n1+1)/2)/(n1*n2)
            low,high = (np.sqrt(np.mean(pp[m],axis=0))*1e6 for m in (~down,down))
            for i,f in enumerate(bins[ch]*10):
                yield dict(tag=tag,state=kind,channel=ch,center_hz=f,up_uv=low[i],down_uv=high[i],
                           delta_db=delta[i],auc_down_high=u[i])


def choose(frame,candidates):
    g = frame[frame.center_hz.isin(np.asarray(candidates)*10)].copy()
    tab = g.groupby("center_hz").agg(delta=("delta_db","median"),auc=("auc_down_high","median"))
    tab["direction"] = np.where(tab.delta>=0,1,-1)
    sign = g.center_hz.map(tab.direction).to_numpy()
    tab["agreement"] = g.assign(matches=(g.delta_db*sign>0)).groupby("center_hz").matches.mean()
    tab["oriented_auc"] = .5+tab.direction*(tab.auc-.5)
    tab["score"] = (tab.oriented_auc-.5).clip(lower=0)*(2*tab.agreement-1).clip(lower=0)
    return tab.sort_values("score",ascending=False,kind="stable").iloc[0]


def results(frames, choices, tags):
    rows, folds = [], []
    for ch in CHANNELS:
        g = frames[(frames.channel==ch)&(frames.state=="active")]
        best = choose(g,choices["all"][ch]); f = int(best.name); sign = int(best.direction)
        pick = g[g.center_hz==f]
        bg = frames[(frames.channel==ch)&(frames.state=="bg")&(frames.center_hz==f)]
        held = []
        for tag in tags:
            train = choose(g[g.tag!=tag],choices[tag][ch]); ff = int(train.name); ss = int(train.direction)
            test, = g[(g.tag==tag)&(g.center_hz==ff)].itertuples(index=False)
            value = .5+ss*(test.auc_down_high-.5)
            held.append(value)
            folds.append(dict(channel=ch,tag=tag,selected_hz=ff,held_auc=value,held_delta_db=test.delta_db,
                              train_direction=ss))
        rows.append(dict(channel=ch,center_hz=f,direction=sign,median_delta_db=pick.delta_db.median(),
                         same_direction=int((sign*pick.delta_db>0).sum()),n_files=len(pick),
                         up_uv=pick.up_uv.median(),down_uv=pick.down_uv.median(),
                         display_auc=best.oriented_auc,held_median_auc=np.median(held),
                         held_same_band=sum(r["selected_hz"]==f for r in folds[-len(tags):]),
                         bg_max_abs_db=bg.delta_db.abs().max()))
    return pd.DataFrame(rows), pd.DataFrame(folds)


def draw(table, frames):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":10,
                         "axes.spines.top":False,"axes.spines.right":False})
    fig,(ax,sep) = plt.subplots(1,2,figsize=(13,6.65),sharey=True,layout="constrained",
                                gridspec_kw={"width_ratios":[1.55,1]})
    j = np.arange(len(table))
    for k,r in enumerate(table.itertuples(index=False)):
        f = frames[(frames.channel==r.channel)&(frames.center_hz==r.center_hz)]
        a,b = f[f.state=="active"],f[f.state=="bg"]
        ax.scatter(b.delta_db,np.full(len(b),k)+.18,marker="x",color="#96938d",s=14,
                   label="背景按相同节奏对齐" if k==0 else None)
        ax.scatter(a.delta_db,np.full(len(a),k)-.07,color="#6194a0",alpha=.82,s=20,
                   label="每点一份循环记录" if k==0 else None)
        ax.scatter(r.median_delta_db,k-.07,color="#163b42",s=36,marker="D",
                   label="文件中位数" if k==0 else None)
        sep.text(1.015,k,f"{r.held_median_auc:.2f}",va="center",fontsize=8.5,color="#334a51")
    ax.axvline(0,color=".48",ls="--",lw=.8)
    ax.set(title="A  各道首选窄带｜平台差及背景对照", xlabel="CH8 下跳后 − 上跳后（dB）",yticks=j,
           yticklabels=[f"CH{r.channel:02d}{'*' if r.channel==11 else ''}   {r.center_hz/1000:.3f} kHz"
                        for r in table.itertuples(index=False)])
    ax.legend(loc="upper center",bbox_to_anchor=(.5,-.13),frameon=False,ncol=3,fontsize=8)
    ax.grid(axis="x",alpha=.18)
    sep.barh(j,table.held_median_auc-.5,left=.5,height=.45,color=np.where(table.held_median_auc>=.75,"#147687","#a4adae"))
    sep.axvline(.5,color=".48",ls="--",lw=.8)
    sep.set(title="B  留一文件：在其他文件重新扫频",xlabel="留出文件 AUC 的中位数（0.5 为随机参考）",xlim=(.38,1.07))
    sep.set_xticks(np.arange(.4,1.01,.1))
    sep.grid(axis="x",alpha=.18)
    ax.set_ylim(len(j)-.42,-.60)
    fig.suptitle("TC2 电池标定｜CH8 以外各通道的最强同步窄带候选",fontsize=16)
    fig.supxlabel("0–200 kHz 同宽扫频，7 个 10 Hz 频点积分。CH8 只标状态；* CH11 单列诊断。留一文件仍属于同批内部复核。",fontsize=9)
    fig.savefig(DEST/"best_band_comparison.png",dpi=180)
    plt.close(fig)


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    rows = json.loads((OUT/"inventory.json").read_text("utf-8"))
    tags = [r["tag"] for r in rows if not r["group"].startswith("403背景")]
    assert len(tags)==11
    edges = pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    cycles = pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    choices, bins = proposals(tags)
    assert TARGET in bins[6]
    records = []
    for row in rows:
        t,power = read_bands(row,bins)
        records.extend(summarize(row,t,power,edges,cycles,bins))
        print(f'{row["tag"]}: computed {sum(map(len,bins.values()))} bands',flush=True)
    frame = pd.DataFrame(records)
    frame.to_csv(DEST/"candidate_by_file.csv",index=False,encoding="utf-8-sig")
    table,folds = results(frame,choices,tags)
    table.to_csv(DEST/"best_by_channel.csv",index=False,encoding="utf-8-sig")
    folds.to_csv(DEST/"held_files.csv",index=False,encoding="utf-8-sig")
    draw(table,frame)
    print(table.round(3).to_string(index=False),flush=True)


if __name__=="__main__":
    main()
