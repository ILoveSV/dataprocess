"""Audit native harmonic energy, cutoff crossings and background time scales."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.fft import rfft

from battery_comb_tracking import interpolate
from compare_highband_backgrounds import BATTERY, FS, NORM, ROOT, SIZE, WIN
from narrowband_transfer_drift import fold_frequency
from tdms_preflight import scan

OUT = ROOT / "analysis/highband_drift_root_cause_20261126"
INV = ROOT / "analysis/background_period_inventory/per_record_fundamentals.csv"
TANK = ROOT / "analysis/tank_narrowband_20261125/records.csv"
SJQ = ROOT / "analysis/sjq_signal_audit_20261125"
COMMON = (2, 3, 5, 6, 7, 9, 10, 12)
ORDERS = np.arange(1, 121)
BASE_COLS = ["f0", "dc", "variance", "mid", "high", "edge", "high_core",
             "direct", "folded", "off_comb", "shifted_control", "power_in_edge_near_80k",
             "p80_100", "p100_120", "p120_140", "p140_160", "p160_180", "p180_200"]


def anchors(inv, key):
    rows = inv[inv.key.isin((key, key + "_stop10")) & inv.verified].drop_duplicates("ch")
    return rows.set_index("ch").frequency_hz.to_dict()


def frequency(p, anchor, df):
    k = round(anchor / df)
    w = round(100 / df)
    ix = p[:, k-w:k+w+1].argmax(1) + k-w
    assert np.all(np.abs(ix-k) < w)
    return interpolate(p, ix) * df


def parts(p, f0):
    """Exact power closure over disjoint masks; predicted centers do not use amplitudes."""
    pred = f0[:, None] * ORDERS
    bins = np.rint(fold_frequency(pred) / 10).astype(int)
    offsets = np.arange(-5, 6)
    ix = np.clip(bins[:, :, None] + offsets, 0, 20000)
    r = np.arange(len(p))[:, None, None]
    mask = np.zeros(p.shape, dtype=np.uint8)
    mask[r, ix] = np.where(pred[:, :, None] <= FS/2, 1, 2)
    direct = pred <= FS/2
    # Native (non-folded) mask takes precedence at overlaps.
    mask[r, np.where(direct[:, :, None], ix, 0)] = 1
    high = p[:, 8000:]
    a = (high * (mask[:, 8000:] == 1)).sum(1)
    b = (high * (mask[:, 8000:] == 2)).sum(1)
    off = (high * (mask[:, 8000:] == 0)).sum(1)
    shift = np.zeros(p.shape, dtype=bool)
    shift[r, np.clip(ix+19, 0, 20000)] = True
    shift &= mask == 0
    sham = (high * shift[:, 8000:]).sum(1)
    assert np.allclose(a+b+off, high.sum(1), rtol=1e-10, atol=1e-20)
    return (a, b, off, sham), bins


class Audit:
    def __init__(self, anchor):
        self.anchor = anchor
        self.tail = np.empty(0)
        self.rows = []
        self.orders = []
        self.order_centers = []

    def push(self, x):
        z = np.r_[self.tail, x]
        n = len(z) // SIZE
        self.tail = z[n*SIZE:].copy()
        for block in np.array_split(z[:n*SIZE].reshape(n, SIZE), max(1, (n+23)//24)):
            if not len(block):
                continue
            dc = block.mean(1)
            p = abs(rfft((block-dc[:, None])*WIN, axis=1))**2 * NORM
            p[:, [0, -1]] *= .5
            f0 = frequency(p, self.anchor, 10)
            split, centers = parts(p, f0)
            band = lambda l, u: p[:, l:u].sum(1)
            sub = [band(k, k+2000+(k==18000)) for k in range(8000, 20000, 2000)]
            self.rows.append(np.column_stack((f0, dc, block.var(1), band(2000, 8000),
                              band(8000, 20001), band(8000, 8100), band(8100, 20001),
                              *split, band(7900, 8100), *sub)))
            j = np.arange(len(block))[:, None, None]
            ix = np.clip(centers[:, :, None] + np.arange(-5, 6), 0, 20000)
            self.orders.append(p[j, ix].sum(2))
            self.order_centers.append(centers*10)


def extract_raw(path, known):
    dest = OUT/(path.stem + ".npz")
    if not dest.exists():
        meta = TdmsFile.read_metadata(path)
        group, = meta.groups()
        chans = group.channels()
        assert len(chans) == 12 and all(np.isclose(c.properties["wf_increment"]*FS, 1) for c in chans)
        acc = {chans[ch-1].path: Audit(known[ch]) for ch in COMMON}
        qc = list(scan(path, on_chunk=lambda k, x: acc[k].push(x) if k in acc else None))
        assert all(r["integrity_ok"] and r["time_compatible"] for r in qc)
        np.savez_compressed(dest, size=path.stat().st_size,
                            a=np.stack([np.vstack(o.rows) for o in acc.values()], axis=1),
                            ord_power=np.stack([np.vstack(o.orders) for o in acc.values()], axis=1),
                            ord_center=np.stack([np.vstack(o.order_centers) for o in acc.values()], axis=1))
    with np.load(dest) as z:
        assert z["size"] == path.stat().st_size
        return z["a"], z["ord_power"], z["ord_center"]


def raw_long(inv):
    pathmap = {}
    for dist in (2, 3, 4):
        m = json.loads((ROOT/f"experiments/20261112_pump/cache/back{dist}/metadata.json").read_text("utf-8"))
        path = Path(m["source"])
        assert path.stat().st_size == m["bytes"]
        pathmap[path] = "pump_STOP"
    for p in sorted(BATTERY.glob("*.tdms")):
        pathmap[p] = "battery_BG"
    assert len(pathmap) == 5
    basic, order_rows, summaries = [], [], []
    for path, family in pathmap.items():
        a, powers, centers = extract_raw(path, anchors(inv, path.name[:14]))
        print("long", path.stem, len(a), flush=True)
        nw = len(a)//50
        start = np.arange(nw)*5
        end = start[-1] + 5
        for j, ch in enumerate(COMMON):
            q = pd.DataFrame(a[:, j], columns=BASE_COLS)
            q["start_s"] = np.arange(len(q))*.1
            v = q[q.start_s<end].groupby(q.start_s//5).mean()
            v["start_s"] = start
            v["ch"] = ch
            v["family"] = family
            v["case"] = path.stem
            basic.append(v)
            pp = powers[:, j]
            hz = centers[:, j]
            e = (q.start_s>=5)&(q.start_s<15)
            for name, l, u in [("35_45",35,45), ("last10",end-10,end)]:
                late = (q.start_s>=l)&(q.start_s<u)
                ref, fin = q.loc[e, BASE_COLS].mean(), q.loc[late, BASE_COLS].mean()
                d = (fin-ref)/ref.high*100
                before, after = pp[e].mean(0), pp[late].mean(0)
                membership = hz >= 80000
                crosses = membership[e | late].any(0) & ~membership[e | late].all(0)
                frozen = (before*(membership[late].mean(0)-membership[e].mean(0))).sum()
                summaries.append(dict(case=path.stem, family=family, ch=ch, interval=name,
                                      f0_pct=100*(fin.f0/ref.f0-1), dc_uv=(fin.dc-ref.dc)*1e6,
                                      high_db=10*np.log10(fin.high/ref.high),
                                      mid_db=10*np.log10(fin.mid/ref.mid),
                                      total_db=10*np.log10(fin.variance/ref.variance),
                                      base_direct_pct=100*ref.direct/ref.high,
                                      base_alias_pct=100*ref.folded/ref.high,
                                      edge_shift_only_pct=frozen/ref.high*100,
                                      edge_order_count=crosses.sum(),
                                      **{f"delta_{k}_pct":d[k] for k in BASE_COLS[4:]}))
                p0 = q.loc[e, "f0"].mean()
                for h, f, g, a0, a1 in zip(ORDERS, hz[e].mean(0), hz[late].mean(0), before, after):
                    if max(a0,a1)/ref.high >= 0.0005:
                        order_rows.append(dict(case=path.stem,family=family,ch=ch,interval=name,
                            order=h,folded=h*p0>200000,early_hz=f,late_hz=g,
                            early_share_pct=a0/ref.high*100,delta_pct=(a1-a0)/ref.high*100,
                            tracked_db=10*np.log10(a1/a0)))
    return pd.concat(basic, ignore_index=True), pd.DataFrame(summaries), pd.DataFrame(order_rows)


def pump_clock(inv):
    records = []
    for day in ("20261111", "20261112"):
        for folder in (ROOT/f"experiments/{day}_pump/cache").iterdir():
            if day == "20261111" and folder.name == "back":
                continue
            m = json.loads((folder/"metadata.json").read_text("utf-8"))
            time = m["wf_start_time"]
            key = Path(m["source"]).name[:14]
            a = anchors(inv, key)
            if not a:
                continue
            with np.load(folder/"features.npz") as z:
                p = z["epoch_psd"][1:3]
                dc = z["slow_mean"][50:150].mean(0)
            for ch in set(COMMON+(1,)) & a.keys():
                health = m["health"][ch-1]
                if health["automatic_bad"] or health["automatic_suspect"]:
                    continue
                v = p[:, ch-1]
                records.append(dict(day=day, case=folder.name, ch=ch, time=time,
                                    f0=np.median(frequency(v, a[ch], 1)),
                                    high=v[:,80000:].sum(1,dtype="float64").mean(),dc=dc[ch-1]))
    return pd.DataFrame(records)


def tank_clock(inv):
    src = pd.read_csv(TANK)
    rows = []
    for r in src[src.medium.eq("control")].itertuples():
        a = anchors(inv, r.file[:14])
        good = sorted((set(map(int,r.channels.split(";"))) & a.keys() & set(COMMON)))
        if not good:
            continue
        with np.load(r.cache) as z:
            p = z["psd"][:, np.asarray(good)-1]
            m = z["mean"][:, np.asarray(good)-1]
        for j,ch in enumerate(good):
            v = p[:,j]
            f = frequency(v, a[ch], 10)
            high = v[:,8000:].sum(1,dtype="float64")*10
            h0, h1 = high[4:10].mean(), high[18:24].mean()
            f0, f1 = f[4:10].mean(), f[18:24].mean()
            rows.append(dict(device=r.detector, group=r.group, case=r.file, time=r.start, ch=ch,
                f0=f0, high=h0, dc=m[20:50,j].mean(), df_pct=100*(f1/f0-1),
                dh_db=10*np.log10(h1/h0), dc_uv=(m[90:120,j].mean()-m[20:50,j].mean())*1e6))
    return pd.DataFrame(rows)


def sjq_clock():
    rows = []
    for r in pd.read_csv(SJQ/"files.csv").itertuples():
        with np.load(SJQ/(Path(r.file).stem+".npz")) as z:
            q = z["metrics"]
        for ch in COMMON:
            v = q[:,ch-1]
            f0, f1 = v[10:30,2].mean(), v[65:85,2].mean()
            h0, h1 = (v[10:30,9]**2).mean(), (v[65:85,9]**2).mean()
            rows.append(dict(case=r.file, condition=r.condition, time=r.start_utc, ch=ch,
                f0=f0, high=h0, dc=v[10:30,0].mean(), df_pct=100*(f1/f0-1),
                dh_db=10*np.log10(h1/h0), dc_uv=(v[65:85,0].mean()-v[10:30,0].mean())*1e6))
    return pd.DataFrame(rows)


def sjq_harmonics(sjq):
    files = {p.name:p for p in Path("D:/Lab/raw/sjq").rglob("*.tdms")}
    bg = sjq.sort_values("time").groupby("case", sort=False).head(1).head(2).case
    rows = []
    for file in bg:
        known = sjq[sjq.case.eq(file)].set_index("ch").f0.to_dict()
        a, _, _ = extract_raw(files[file], known)
        before, after = (pd.DataFrame(x, columns=BASE_COLS, index=COMMON)
                         for x in (a[10:30].mean(0),a[65:85].mean(0)))
        d = (after-before).div(before.high,axis=0)*100
        for ch in COMMON:
            rows.append(dict(case=file,ch=ch,high_db=10*np.log10(after.loc[ch,"high"]/before.loc[ch,"high"]),
                             f0_pct=100*(after.loc[ch,"f0"]/before.loc[ch,"f0"]-1),
                             **{f"delta_{k}_pct":d.loc[ch,k] for k in BASE_COLS[4:]}))
    return pd.DataFrame(rows)


def relative(q, power="high"):
    p = q.pivot(index="start_s", columns="ch", values=power)
    f = q.pivot(index="start_s", columns="ch", values="f0")
    return 10*np.log10(p/p.iloc[1:3].mean()), 100*(f/f.iloc[1:3].mean()-1)


def association(long):
    traces = {case: relative(g) for case,g in long.groupby("case")}
    cases = long.drop_duplicates("case").set_index("case").family
    rows, held = [], []
    for case, (p, f) in traces.items():
        i, j = np.triu_indices(len(p.columns), 1)
        cross = p.corr().to_numpy()[i,j]
        modules = (p.columns.to_numpy()-1)//4
        same = modules[i]==modules[j]
        pc = np.linalg.svd(p-p.mean(), compute_uv=False)**2
        rows.append(dict(case=case, family=cases[case],
            common_spearman=p.median(axis=1).corr(f.median(axis=1), method="spearman"),
            increment_spearman=p.median(axis=1).diff().corr(f.median(axis=1).diff(), method="spearman"),
            cross_channel_r_median=np.median(cross), same_module_r=np.median(cross[same]),
            across_module_r=np.median(cross[~same]), pc1_share=pc[0]/sum(pc)))
        train = [(a,b) for k,(a,b) in traces.items() if k!=case and cases[k]=="pump_STOP"]
        slopes = [(a*b).sum()/b.pow(2).sum() for a,b in train]
        beta = pd.concat(slopes,axis=1).median(axis=1)
        err = p-f*beta
        for ch in p:
            held.append(dict(case=case,ch=ch,beta_db_per_pct=beta[ch],
                end_drift_db=p[ch].iloc[-2:].mean(),end_residual_db=err[ch].iloc[-2:].mean(),
                rms_drift_db=np.sqrt(p[ch].pow(2).mean()),rms_residual_db=np.sqrt(err[ch].pow(2).mean())))
    return pd.DataFrame(rows), pd.DataFrame(held)


def isolated(orders):
    rows = []
    for case,g in orders[orders.interval.eq("last10") & ~orders.folded].groupby("case"):
        with np.load(OUT/(case+".npz")) as z:
            center = z["ord_center"]
        for r in g.itertuples():
            x = center[:,COMMON.index(r.ch)]
            h = r.order-1
            if not ((21000 <= x[:,h].min() and x[:,h].max() <= 79000) or
                    (81000 <= x[:,h].min() and x[:,h].max() <= 199000)):
                continue
            d = abs(x-x[:,[h]])
            d[:,h] = FS
            if d.min() > 150:
                row = r._asdict()
                row.pop("Index")
                rows.append(dict(**row, band="high" if r.early_hz>80000 else "mid",
                                 min_other_ridge_gap_hz=d.min()))
    return pd.DataFrame(rows)


def common_file_clock(clock):
    out = []
    for day,g in clock.groupby("day"):
        g = g[g.ch.isin(COMMON)].sort_values("time").copy()
        n = g.groupby("ch").case.nunique()
        g = g[g.ch.isin(n[n==g.case.nunique()].index)]
        for k, multiplier in [("f0",100),("high",None)]:
            ratio = g[k]/g.groupby("ch")[k].transform("first")
            g[k+"_rel"] = multiplier*(ratio-1) if multiplier else 10*np.log10(ratio)
        h = g.groupby(["case","time"],as_index=False).agg(f0_pct=("f0_rel","median"),
                    high_db=("high_rel","median"),channels=("ch",lambda x:";".join(map(str,sorted(x)))))
        h["day"] = day
        out.append(h.sort_values("time"))
    return pd.concat(out, ignore_index=True)


def tank_group_clock(tank):
    rows = []
    for (dev,setup),g in tank.groupby(["device","group"]):
        g = g.sort_values("time").copy()
        counts = g.groupby("ch").case.nunique()
        g = g[g.ch.isin(counts[counts==g.case.nunique()].index)]
        for col in ("f0","high"):
            g[col] = g[col]/g.groupby("ch")[col].transform("first")
        g["f0_pct"] = (g.f0-1)*100
        g["high_db"] = 10*np.log10(g.high)
        a = g.groupby("time")[["f0_pct","high_db"]].median()
        rows.append(dict(device=dev,setup=setup,files=len(a),channels=g.ch.nunique(),
                         minutes=(pd.Timestamp(a.index[-1])-pd.Timestamp(a.index[0])).total_seconds()/60,
                         **a.iloc[-1].to_dict()))
    return pd.DataFrame(rows)


def plot(long, clock, summary):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig, axs = plt.subplots(2,2,figsize=(13,8),layout="constrained")
    colors = plt.get_cmap("tab10")
    names = ["11.12 停机 2 m","11.12 停机 3 m","11.12 停机 4 m","11.20 电池背景①","11.20 电池背景②"]
    for i,(name,(case,g)) in enumerate(zip(names,long.groupby("case"))):
        p,f = relative(g)
        axs[0,0].plot(p.index+2.5,p.median(axis=1),color=colors(i),label=name)
        axs[0,1].plot(f.index+2.5,f.median(axis=1),color=colors(i),label=name)
    axs[0,0].set(title="A. 全程无目标：高频带功率",ylabel="相对 5–15 s (dB)",xlabel="采集经过时间 (s)")
    axs[0,0].legend(fontsize=8)
    axs[0,1].set(title="B. 同一批通道的基频",ylabel="相对 5–15 s (%)",xlabel="采集经过时间 (s)")
    ax = axs[1,0]
    ay = ax.twinx()
    for di,(day,g) in enumerate(clock.groupby("day")):
        t = pd.to_datetime(g.time)
        x = (t-t.iat[0]).dt.total_seconds()/60
        name = str(day)[-2:]+"日"
        ax.plot(x,g.high_db,color=colors(di),marker="o",label=name+"功率")
        ay.plot(x,g.f0_pct,color=colors(di),marker="s",ls="--",label=name+"基频")
    ax.set(title="C. 跨文件：每份记录开始的停机段", ylabel="带功率相对首份 (dB)",xlabel="距当天首份记录 (min)")
    ay.set_ylabel("基频相对首份 (%)")
    ax.legend(ax.lines+ay.lines,[x.get_label() for x in ax.lines+ay.lines],fontsize=8,loc="center right")
    ax = axs[1,1]
    d = summary[summary.interval.eq("last10")].groupby("case").median(numeric_only=True)
    columns = ["delta_high_pct","delta_direct_pct","delta_off_comb_pct","edge_shift_only_pct"]
    labels = ["全带净增量","直接谐波附近","梳齿外","只移动、不变幅"]
    for i,(col,label) in enumerate(zip(columns,labels)):
        ax.bar(np.arange(len(d))+(i-1.5)*.19,d[col],width=.18,label=label)
    ax.set(title="D. 末段高频变化分解（逐通道取中位数）",ylabel="初始高频带功率的百分比 (%)",
           xticks=np.arange(len(d)),xticklabels=["停机2 m","停机3 m","停机4 m","电池①","电池②"])
    ax.legend(fontsize=8)
    for ax in axs.flat:
        ax.grid(axis="y",alpha=.22)
    fig.suptitle("80–200 kHz 背景漂移：同一记录与同一天的证据")
    fig.savefig(OUT/"mechanism.png",dpi=155)
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    inv = pd.read_csv(INV)
    long, summary, orders = raw_long(inv)
    pump, tank, sjq = pump_clock(inv), tank_clock(inv), sjq_clock()
    assoc, held = association(long)
    clock = common_file_clock(pump)
    for name, data in [("long_timeseries",long),("long_spectral_budget",summary),
                       ("tracked_orders",orders),("pump_clock",pump),("pump_common_clock",clock),
                       ("tank_controls",tank),("tank_groups_clock",tank_group_clock(tank)),
                       ("sjq_time",sjq),("long_association",assoc),
                       ("held_frequency_correction",held),("isolated_orders",isolated(orders)),
                       ("sjq_background_spectral_budget",sjq_harmonics(sjq))]:
        data.to_csv(OUT/(name+".csv"),index=False,encoding="utf-8-sig")
    plot(long,clock,summary)


if __name__ == "__main__":
    main()
