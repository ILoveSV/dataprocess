"""Stack battery calibration cycles triggered only by the archived CH8 edges."""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from battery_20261120_test import OUT, sections

DEST = OUT / "ch8_triggered_stack"
PHASE = (np.arange(100) + .5) / 100
PRIMARY = np.array([0, 1, 2, 3, 4, 5, 6, 8, 9, 11])
OFFSETS = np.arange(-3000, 3001, 10)
PERMUTATIONS = 20000


def refine(ms, candidates):
    """Find the maximum signed 40 ms step within 0.35 s of the coarse edge."""
    cs = np.r_[0., np.cumsum(ms[:, 7])]
    out = []
    for t, delta in candidates[["time_s", "delta_mv"]].itertuples(index=False, name=None):
        polarity = int(np.sign(delta))
        i = np.arange(max(40, round(t*1000)-350), min(len(ms)-39, round(t*1000)+351))
        score = polarity * (cs[i+40] + cs[i-40] - 2*cs[i]) / 40
        j = np.argmax(score)
        out.append((int(i[j]), polarity, t, score[j]))
    return out


def cycle_triplets(edges):
    i = 0
    while i+2 < len(edges):
        a, b, c = edges[i:i+3]
        if a[1] == c[1] == -b[1] and all(4000 <= x <= 6000 for x in (b[0]-a[0], c[0]-b[0])):
            yield a[0], b[0], c[0], a[1]
            i += 2
        else:
            i += 1


def phase_profiles(cs, cycles):
    profiles = []
    for a, b, c, polarity in cycles:
        bins = np.rint(np.r_[np.linspace(a,b,51), np.linspace(b,c,51)[1:]]).astype(int)
        time = ((bins[:-1]+bins[1:])/2 - a)/(c-a)
        profiles.append((np.diff(cs[bins],axis=0)/np.diff(bins)[:,None], polarity, time))
    return profiles


def cycle_statistics(profiles):
    # Fit the difference of the interior plateaus with a constant and linear drift
    # in unrotated time, so a simple baseline ramp is not counted as a state change.
    keep = ((PHASE>.1) & (PHASE<.4)) | ((PHASE>.6) & (PHASE<.9))
    state = (PHASE[keep]<.5).astype(float)
    displayed, null = [], []
    for p, sign, time in profiles:
        weights = np.linalg.pinv(np.column_stack([np.ones(keep.sum()), time[keep], state]))[2]
        centered = p - p.mean(axis=0)
        displayed.append(np.roll(centered, 50 if sign>0 else 0, axis=0))
        slides = np.stack([np.roll(centered,j,axis=0)[keep] for j in range(100)])
        null.append((-sign) * np.einsum("w,swc->sc",weights,slides))
    return np.asarray(displayed), np.mean(null,axis=0)


def edge_statistics(cs, edges):
    shown, slides = [], []
    bins = np.arange(-500,501,10)
    for k, polarity in edges:
        shifted = k+OFFSETS
        delta = ((cs[shifted+50]-cs[shifted+10]) - (cs[shifted-10]-cs[shifted-50])) / 40
        slides.append((polarity,delta))
        y = np.diff(cs[k+bins],axis=0)/10
        shown.append((polarity,y-y[:20].mean(axis=0)))
    stats = {"edge_null":np.mean([-s*x for s,x in slides],axis=0)}
    for polarity,key in [(-1,"down_null"),(1,"up_null")]:
        subset = [x for s,x in slides if s==polarity]
        if subset:
            stats[key] = np.mean(subset,axis=0)
    return shown, stats


def phase_test(tables, true_index, seed):
    rng = np.random.default_rng(seed)
    obs = np.mean(tables[:,true_index],axis=0)
    pick = rng.integers(tables.shape[1],size=(PERMUTATIONS,len(tables)))
    sims = tables[np.arange(len(tables)),pick].mean(axis=1)
    sd = np.maximum(sims.std(axis=0),1e-12)
    maxstat = np.max(np.abs(sims[:,PRIMARY]/sd[PRIMARY]),axis=1)
    p = np.full(12,np.nan)
    p[PRIMARY] = (1 + (maxstat[:,None]>=np.abs(obs[PRIMARY]/sd[PRIMARY])).sum(axis=0))/(1+len(sims))
    return obs, sd, p


def draw(active, controls, mode):
    plt.rcParams.update({"font.family":"Microsoft YaHei", "axes.unicode_minus":False})
    fig, axes = plt.subplots(4,3,figsize=(13,10),layout="constrained")
    x = PHASE*10 if mode=="cycle" else np.arange(-495,500,10)
    if mode=="cycle":
        curves = [(average(active,"cycle","front"),"#23628b","正面"),
                  (average(active,"cycle","side"),"#bd6233","侧面"),
                  (average(controls,"cycle"),"#777777","背景伪触发")]
    else:
        curves = [(edge_profile(active,-1),"#23628b","下跳"),
                  (edge_profile(active,1),"#bd6233","上跳")]
    for j,ax in enumerate(axes.flat):
        scale = .001 if j==7 else 1
        ax.axhline(0,color=".73",lw=.6)
        ax.axvline(5 if mode=="cycle" else 0,color=".7",ls=":",lw=.7)
        for y,color,label in curves:
            ax.plot(x,y[:,j]*scale,color=color,label=label,lw=1.25)
        ax.set(title=f"CH{j+1}"+("（触发参考）" if j==7 else "（质检未纳入）" if j==10 else ""),
               ylabel="mV" if j==7 else "µV")
    axes[0,0].legend(loc="best",fontsize=8)
    if mode=="cycle":
        fig.suptitle("CH8 触发整周期叠加 · TC2 电池 2 m",fontsize=16)
        fig.supxlabel("归一化周期（等效秒）：0 = CH8 下跳，5 = CH8 上跳；各文件等权，各通道独立纵轴")
    else:
        fig.suptitle("CH8 通断瞬间叠加 · TC2 电池 2 m",fontsize=16)
        fig.supxlabel("相对 CH8 边沿 (ms)；每点 10 ms 均值；各文件等权，各通道独立纵轴")
    fig.savefig(DEST/f"{mode}_stack.png",dpi=145)
    plt.close(fig)


def average(rows, key, group=None):
    return np.array([r[key] for r in rows if key in r and (group is None or r["orientation"]==group)]).mean(0)


def edge_profile(rows, polarity):
    return np.mean([np.mean([y for s,y in r["edge_curves"] if s==polarity],axis=0)
                    for r in rows if "edge_curves" in r and any(s==polarity for s,_ in r["edge_curves"])],axis=0)


def main():
    DEST.mkdir(exist_ok=True)
    rows = json.loads((OUT/"inventory.json").read_text(encoding="utf-8"))
    coarse = pd.read_csv(OUT/"ch8_edges.csv",dtype={"tag":str})
    active, controls, edge_rows, cycle_rows = [], [], [], []
    for r in rows:
        tag, group = r["tag"], r["group"]
        with np.load(OUT/"cache"/f"{tag}.npz") as z:
            ms = z["ms_dc"].astype(np.float64)*1e6
        cs = np.vstack((np.zeros(12),np.cumsum(ms,axis=0)))
        edges = refine(ms,coarse[coarse.tag==tag])
        for state, start, end in sections(group,r["duration_s"]):
            lo,hi = round(start*1000),min(round(end*1000),len(ms))
            orientation = "side" if "侧面" in group else "front"
            if state=="active":
                use = [e for e in edges if lo<=e[0]<hi]
                triplets = list(cycle_triplets(use))
                edge_used = [e[:2] for e in use if lo+3050<=e[0]<=hi-3050]
                edge_rows.extend(dict(tag=tag,coarse_s=t,time_s=k/1000,polarity=s,
                                      refinement_step_uv=d,edge_used=(k,s) in edge_used)
                                 for k,s,t,d in use)
            else:
                # Same cadence, but no real switching signal in these sections.
                starts = range(lo+3100,hi-10100-3100,10100)
                triplets = [(a,a+5200,a+10100,-1) for a in starts]
                edge_used = [(k,s) for a,b,_,_ in triplets for k,s in ((a,-1),(b,1))]
            rec = dict(tag=tag,state=state,orientation=orientation,
                       cycles=len(triplets),edges=len(edge_used))
            if triplets:
                profiles, rec["phase_null"] = cycle_statistics(phase_profiles(cs,triplets))
                rec["cycle"] = profiles.mean(0)
                cycle_rows.extend(dict(tag=tag,state=state,start_s=a/1000,mid_s=b/1000,
                                       end_s=c/1000,starting_polarity=s) for a,b,c,s in triplets)
            if edge_used:
                rec["edge_curves"],edge_metrics = edge_statistics(cs,edge_used)
                rec.update(edge_metrics)
            (active if state=="active" else controls).append(rec)

    pd.DataFrame(edge_rows).to_csv(DEST/"edges.csv",index=False)
    pd.DataFrame(cycle_rows).to_csv(DEST/"cycles.csv",index=False)
    records = []
    metrics = [("phase_null",0)]+[(name,len(OFFSETS)//2)
                                for name in ("edge_null","down_null","up_null")]
    for family,index in metrics:
        sample = [r for r in active if family in r]
        obs,sd,p = phase_test(np.stack([r[family] for r in sample]),index,index+20261124)
        front,side = [np.mean([r[family][index] for r in sample if r["orientation"]==s],axis=0)
                      for s in ("front","side")]
        bg = np.stack([r[family][index] for r in controls if family in r])
        # Alternate whole files separately within each orientation, never adjacent cycles.
        split = [[],[]]
        for s in ("front","side"):
            for i,r in enumerate(r for r in sample if r["orientation"]==s):
                split[i%2].append(r[family][index])
        split_a,split_b = [np.mean(a,axis=0) for a in split]
        for j in range(12):
            records.append(dict(metric=family,ch=j+1,files=len(sample),mean_uv=obs[j],
                                front_uv=front[j],side_uv=side[j],split_a_uv=split_a[j],split_b_uv=split_b[j],
                                null_sd_uv=sd[j],p_10_channels=p[j],
                                p_adjusted=min(1,len(metrics)*p[j]) if np.isfinite(p[j]) else None,
                                bg_mean_uv=bg[:,j].mean(),bg_max_abs_uv=np.abs(bg[:,j]).max()))
    pd.DataFrame(records).to_csv(DEST/"summary.csv",index=False,float_format="%.7g")
    per_file = []
    for r in active+controls:
        for j in range(12):
            per_file.append(dict(tag=r["tag"],state=r["state"],orientation=r["orientation"],ch=j+1,
                                 cycles=r["cycles"],edges=r["edges"],
                                 phase_uv=r["phase_null"][0,j] if "phase_null" in r else None,
                                 edge_uv=r["edge_null"][len(OFFSETS)//2,j] if "edge_null" in r else None))
    pd.DataFrame(per_file).to_csv(DEST/"per_file.csv",index=False)
    draw(active,controls,"cycle")
    draw(active,controls,"edge")
    print([(r["tag"],r["cycles"],r["edges"]) for r in active+controls])


if __name__=="__main__":
    main()
