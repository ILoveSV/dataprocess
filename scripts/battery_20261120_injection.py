"""Replay normalized digital responses on the four battery background sections."""
import argparse
import json

import numpy as np
import pandas as pd

from battery_20261120_stack import (
    DEST as STACK, OFFSETS, OUT, PERMUTATIONS, PRIMARY,
    cycle_statistics, edge_statistics, phase_profiles, plt, sections,
)

DEST = STACK / "injection"
PERIOD = 10100
DOWN_TO_UP = 5200
LEVELS_UV = np.array([0, 1, 2, 4.21, 5, 10, 11.52, 15, 20, 30, 40, 60, 80, 120])
METRICS = (("CH6_edge", 5, len(OFFSETS)//2), ("CH10_cycle", 9, 0))
FAMILIES = 4
ALPHA = .05


def schedule(start, count):
    cycles = [(a, a+DOWN_TO_UP, a+PERIOD, -1)
              for a in range(start, start+count*PERIOD, PERIOD)]
    edges = [(k,s) for a,b,_,_ in cycles for k,s in ((a,-1),(b,1))]
    return cycles, edges


def cumulative(x):
    return np.concatenate((np.zeros((1,x.shape[1])),np.cumsum(x,axis=0)),axis=0)


def tables(cs, start, count):
    cycles,edges = schedule(start,count)
    _, phase = cycle_statistics(phase_profiles(cs,cycles))
    _, short = edge_statistics(cs,edges)
    return short["edge_null"], phase


def templates(count):
    # A unit negative contrast in each relevant metric, not a raw peak-to-peak value.
    start = 3100
    cycles,edges = schedule(start,count)
    x = np.zeros((cycles[-1][2]+3100,2))
    for a,b,c,_ in cycles:
        x[a:b,1],x[b:c,1] = -.5,.5
    for k,s in edges:
        x[k:k+100,0] = s
    edge,phase = tables(cumulative(x),start,count)
    edge,phase = edge[:,0],phase[:,1]
    np.testing.assert_allclose([edge[len(OFFSETS)//2],phase[0]],[-1,-1],atol=1e-11)
    return edge,phase


def backgrounds():
    rows = json.loads((OUT/"inventory.json").read_text(encoding="utf-8"))
    out = []
    for rec in rows:
        bg = [(a,b) for state,a,b in sections(rec["group"],rec["duration_s"]) if state=="bg"]
        if bg:
            with np.load(OUT/"cache"/f'{rec["tag"]}.npz') as z:
                x = z["ms_dc"][:,PRIMARY].astype(float)*1e6
            a,b = bg[0]
            lo,hi = round(a*1000),min(round(b*1000),len(x))
            # Use the same starts for all counts, without moving into adjacent active data.
            starts = np.arange(lo+3050,hi-3*PERIOD+1,100)
            if not len(starts):
                raise ValueError(f'Background too short: {rec["tag"]}')
            out.append((rec["tag"],cumulative(x),starts))
    return out


def replay(bg_tables, unit, picks, target, true_index):
    """Evaluate the original max-|t| phase-null rule on x_bg + a*s."""
    sampled = bg_tables[np.arange(len(bg_tables)),picks].mean(axis=1)
    observed = bg_tables[:,true_index].mean(axis=0)
    null_sd = np.maximum(sampled.std(axis=0),1e-12)
    others = np.arange(len(PRIMARY)) != target
    other_max = np.max(np.abs(sampled[:,others]/null_sd[others]),axis=1)
    target_null = sampled[:,target,None] + unit[picks].mean(axis=1)[:,None]*LEVELS_UV
    denom = np.maximum(target_null.std(axis=0),1e-12)
    threshold = np.abs((observed[target]+unit[true_index]*LEVELS_UV)/denom)
    target_z = np.abs(target_null)/denom
    exceeded = ((other_max[:,None]>=threshold) | (target_z>=threshold)).sum(axis=0)
    p = np.minimum(1,FAMILIES*(1+exceeded)/(1+len(picks)))
    return p, observed[target] + unit[true_index]*LEVELS_UV


def plot(result):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axes = plt.subplots(1,2,figsize=(11,4.4),layout="constrained",sharey=True)
    for ax,(name,_,_) in zip(axes,METRICS):
        for (count,rows),color in zip(result[result.metric==name].groupby("cycles_per_section"),
                                      ("#71839a","#157b76","#b55d37")):
            ax.plot(rows.amplitude_uv,100*rows.detection_rate,"o-",ms=3.5,color=color,
                    label=f"每段 {count} 周期，共 {4*count} 个")
        ax.axhline(90,color=".55",ls=":",lw=1)
        ax.axvline(4.21 if name=="CH6_edge" else 11.52,color=".55",ls="--",lw=1)
        ax.set(title="CH6：100 ms 矩形边沿" if name=="CH6_edge" else "CH10：整周期双电平",
               xlabel="注入幅值 (µV)",ylim=(-2,102))
        ax.set_xscale("symlog",linthresh=2)
        ticks = [0,1,2,5,10,20,40,120]
        ax.set_xticks(ticks,ticks)
        ax.set_xlim(-.15,135)
        ax.grid(alpha=.22)
    axes[0].set_ylabel("检出率 (%)")
    axes[0].legend(loc="upper left",fontsize=8)
    fig.suptitle("真实背景中的数字注入检出率｜TC2 电池标定")
    fig.savefig(DEST/"detection_curves.png",dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials",type=int,default=400)
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    DEST.mkdir(exist_ok=True)
    bg = backgrounds()
    rng = np.random.default_rng(20261124)
    starts = np.column_stack([rng.choice(starts,args.trials) for _,_,starts in bg])
    picks = [rng.integers(size,size=(PERMUTATIONS,len(bg))) for size in (len(OFFSETS),100)]
    rows,logs = [],[]
    for count in (1,2,3):
        unit_tables = templates(count)
        trials = [[],[]]
        for trial,start_vec in enumerate(starts):
            noise = list(zip(*(tables(cs,int(start),count) for (_,cs,_),start in zip(bg,start_vec))))
            for i,(name,ch,k) in enumerate(METRICS):
                p,estimate = replay(np.stack(noise[i]),unit_tables[i],picks[i],
                                    int(np.flatnonzero(PRIMARY==ch)[0]),k)
                trials[i].append(p <= ALPHA)
                logs.extend(dict(metric=name,cycles_per_section=count,trial=trial+1,
                                 starts_s=";".join(f"{s/1000:.3f}" for s in start_vec),
                                 amplitude_uv=a,p_adjusted=pv,estimated_uv=v)
                            for a,pv,v in zip(LEVELS_UV,p,estimate))
        for (name,_,_),det in zip(METRICS,trials):
            for a,hits in zip(LEVELS_UV,np.sum(det,axis=0)):
                rows.append(dict(metric=name,cycles_per_section=count,total_cycles=count*len(bg),
                                 amplitude_uv=a,trials=args.trials,hits=int(hits),
                                 detection_rate=hits/args.trials))
        print(f"{count} cycles/section: {args.trials} replays each with {len(bg)} sections",flush=True)
    result = pd.DataFrame(rows)
    result.to_csv(DEST/"detection_rates.csv",index=False)
    pd.DataFrame(logs).to_csv(DEST/"trials.csv",index=False,float_format="%.7g")
    edge,cycle = templates(1)
    (DEST/"config.json").write_text(json.dumps(dict(
        seed=20261124,background_tags=[tag for tag,_,_ in bg],
        start_grid_s=[list(starts[[0,-1]]/1000) for _,_,starts in bg],
        n_trials=args.trials,permutations=PERMUTATIONS,alpha=ALPHA,metric_families=FAMILIES,
        noiseless_offset_fraction_matching_aligned={
            key:float(np.mean(np.abs(x)>=1-1e-10))
            for key,x in [("CH6_edge",edge),("CH10_cycle",cycle)]},
        period_s=PERIOD/1000,down_to_up_s=DOWN_TO_UP/1000),indent=2),encoding="utf-8")
    plot(result)


if __name__=="__main__":
    main()
