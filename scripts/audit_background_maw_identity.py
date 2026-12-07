"""Audit file-level M/A/W for channel identity, same-day matching, and QC alerts."""
from itertools import combinations
from pathlib import Path
import json

import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from nptdms import TdmsFile

from background_maw import FS, METRICS, SECONDS, WINDOW, WindowStats
from shape_plots import plt

ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / "analysis"
OUT = ANALYSIS / "background_maw_identity_20261126"
ORDINARY = [1, 2, 3, 4, 5, 6, 7, 9, 10, 12]
MODES = {"M":[0], "A":[1], "W":[2], "M+A":[0, 1], "MAW":[0, 1, 2]}
ALERT_FLOOR = np.array([50, 1, .2]) * 1e-6
ALERT_LIMIT = 8
REVIEWED = {("143603", 1), ("144118", 1), ("144118", 2), ("144609", 1),
            ("144609", 2), ("145529", 1)}


def load():
    folder = ANALYSIS / "background_reliability"
    d = pd.read_csv(folder / "per_record.csv", encoding="utf-8-sig")
    d = d.assign(family=np.where(d.subset.str.startswith("tank"), "tank", "battery"),
                 group=d.group_path, setup=d.group_path, role="dedicated_background")
    p = pd.read_csv(ANALYSIS / "pump_nov_background_repeatability/per_record.csv",
                    dtype={"day":str}, encoding="utf-8-sig")
    p = p.assign(path=p.source, detector="TC2", family="pump", subset="pump_stop",
                 setup=p.distance_m.astype(str), day=p.day.map({"11.11":"2026-11-11", "11.12":"2026-11-12"}))
    p = p.assign(group=p.day+"/"+p.setup)
    ids = ["path", "day", "detector", "family", "subset", "setup", "group", "role", "channel", "eligible"]
    f = pd.concat([d[ids+["metric", "value_v"]], p[ids+["metric", "value_v"]]])
    f = f.pivot(index=ids, columns="metric", values="value_v").reset_index()
    if (f.path.nunique() != 100 or f.duplicated(["path", "channel"]).any()
            or not np.isfinite(f[list(METRICS)]).all().all()
            or (f[["A", "W"]] <= 0).any().any()):
        raise ValueError("Unexpected archive shape, missing data, or invalid RMS")
    f["name"] = f.path.apply(lambda s: Path(s).name)
    f["stamp"] = f.name.str.slice(8, 14)
    return f


def identify(f):
    d = f[f.eligible & f.channel.isin(ORDINARY)].copy()
    d[["A", "W"]] = np.log(d[["A", "W"]])
    features = list(METRICS)
    trials = []

    def fold(train, test, protocol, candidates):
        centers = train.groupby("channel")[features].median()
        if centers.index.tolist() != candidates or test.empty:
            return
        error = train[features].to_numpy() - centers.loc[train.channel].to_numpy()
        scale = np.maximum(np.median(abs(error), axis=0), [50e-6, .001, .02])
        delta = (test[features].to_numpy()[:, None, :] - centers.to_numpy()[None, :, :])/scale
        for mode, j in MODES.items():
            pred = centers.index.to_numpy()[np.argmin((delta[:, :, j]**2).sum(axis=2), axis=1)]
            for r, guess in zip(test.itertuples(), pred):
                trials.append(dict(protocol=protocol, detector=r.detector, family=r.family, day=r.day,
                                   path=r.path, channel=r.channel, mode=mode, pred=int(guess)))

    d = d[~(d.detector.eq("TC1") & d.channel.eq(12))]
    expected = {"TC1":ORDINARY[:-1], "TC2":ORDINARY}
    for (det, _), group in d.groupby(["detector", "group"]):
        for path, test in group.groupby("path"):
            fold(group[group.path.ne(path)], test, "within_setup", expected[det])
    for (det, fam), group in d.groupby(["detector", "family"]):
        for day, test in group.groupby("day"):
            if fam == "pump":
                for setup, tf in test.groupby("setup"):
                    fold(group[group.day.ne(day) & group.setup.eq(setup)], tf, "pump_hold_day", expected[det])
            if fam == "tank":
                fold(group[group.day.ne(day)], test, "tank_hold_day_setup", expected[det])
    tc2 = d[d.detector.eq("TC2")]
    for fam, test in tc2.groupby("family"):
        fold(tc2[tc2.family.ne(fam)], test, "hold_family", expected["TC2"])
    t = pd.DataFrame(trials)
    t["correct"] = t.pred.eq(t.channel)
    summary = t.groupby(["protocol", "detector", "mode"]).agg(
        files=("path", "nunique"), n=("correct", "size"), correct=("correct", "sum")).reset_index()
    return t, summary


def date_matching(f):
    d = f[f.family.eq("pump") & f.channel.isin(ORDINARY)]
    channels = d.groupby("channel").eligible.all()
    common = channels[channels].index
    cols = list(METRICS)
    pairs, deltas = [], []
    for distance, group in d[d.channel.isin(common)].groupby("setup"):
        files = [(g.iloc[0], g.set_index("channel").loc[common, cols].to_numpy())
                 for _, g in group.groupby("path")]
        for (r1, x), (r2, y) in combinations(files, 2):
            pairs.append(dict(distance=distance, a=r1["name"], b=r2["name"], role_a=r1.role,
                              role_b=r2.role, different=bool(r1.day!=r2.day)))
            deltas.append(abs(x-y))
    p, dx = pd.DataFrame(pairs), np.stack(deltas)
    trials = []
    for distance in p.distance.unique():
        train = p.distance.ne(distance).to_numpy()
        label = p.different.to_numpy()
        scale = np.maximum(np.median(dx[train & ~label], axis=0), 1e-9)
        per_metric = np.median(dx / scale, axis=1)
        for mode, j in MODES.items():
            score = per_metric[:, j].mean(axis=1)
            vals = np.unique(score[train])
            cuts = np.r_[0, (vals[1:]+vals[:-1])/2, np.nextafter(vals[-1], np.inf)]
            quality = np.array([.5*(np.mean(score[train & label]>c)+np.mean(score[train & ~label]<=c))
                                for c in cuts])
            best = cuts[quality==quality.max()]
            cut = float(best[np.argmin(abs(best-1))])
            for i in np.flatnonzero(~train):
                row = pairs[i] | dict(mode=mode, score=float(score[i]), threshold=cut,
                                      correct=bool((score[i]>cut)==label[i]))
                trials.append(row)
    t = pd.DataFrame(trials)
    return t, t.groupby(["mode", "different"]).correct.agg(["size", "sum"]).reset_index(), common.tolist()


def anomalies(f):
    trials = []
    for _, pool in f.groupby(["detector", "day", "subset", "channel"]):
        ref = pool[pool.eligible]
        for r in pool.itertuples():
            refs = {
                "same_setup": ref[ref.group.eq(r.group) & ref.path.ne(r.path)],
                "other_setups": ref[ref.group.ne(r.group)] if r.family == "tank" else ref.iloc[:0],
            }
            for mode, q in refs.items():
                if len(q) < (3 if mode=="same_setup" else 6) or (mode=="other_setups" and q.group.nunique()<2):
                    continue
                x = q[list(METRICS)].to_numpy()
                base = np.median(x, axis=0)
                scale = np.maximum(1.4826*np.median(abs(x-base),axis=0), ALERT_FLOOR)
                val = np.array([r.M, r.A, r.W])
                z = (val-base)/scale
                hit = abs(z) >= ALERT_LIMIT
                row = dict(mode=mode, name=r.name, path=r.path, day=r.day, detector=r.detector,
                           setup=r.setup, ch=r.channel, eligible=bool(r.eligible), reference_n=len(q),
                           extra_groups=q.group.nunique(), alarm=bool(hit.any()),
                           alarm_features="".join(m for m,h in zip(METRICS,hit) if h),
                           reviewed=bool(r.detector=="TC2" and r.day=="2026-11-10" and (r.stamp,r.channel) in REVIEWED))
                trials.append(row | dict(zip(METRICS,val)) | dict(zip(("ref_M","ref_A","ref_W"),base))
                              | dict(zip(("z_M","z_A","z_W"),z)))
    return pd.DataFrame(trials)


def save(name, df):
    (OUT / f"{name}.json").write_text(df.to_json(orient="records", force_ascii=False, indent=1,
                                                double_precision=15), encoding="utf-8")


def plot(identity, same_day, alert):
    plt.rcParams.update({"font.family":"Microsoft YaHei", "axes.unicode_minus":False,
                         "axes.spines.top":False, "axes.spines.right":False})
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.5), layout="constrained")
    ax, day, out = axes
    colors = ["#1b7485", "#a55b26", "#8b5794", "#778c44", "#3d6654"]
    sets = [("within_setup", "TC2", "同配置\nTC2"), ("pump_hold_day", "TC2", "水泵跨日\nTC2"),
            ("tank_hold_day_setup", "TC1", "水桶跨日/配置\nTC1"), ("hold_family", "TC2", "跨实验类型\nTC2")]
    for i,(mode,color) in enumerate(zip(MODES,colors)):
        ys = []
        for protocol, dev, _ in sets:
            row, = identity[(identity.protocol==protocol)&(identity.detector==dev)&(identity["mode"]==mode)].itertuples()
            ys.append(100*row.correct/row.n)
        ax.bar(np.arange(len(sets))+(i-2)*.155, ys, width=.14, color=color, label=mode)
    ax.set(title="A  通道识别：整条记录留出", ylabel="普通通道认对比例（%）", ylim=(0,109),
           xticks=range(len(sets)), xticklabels=[s[2] for s in sets])
    ax.legend(ncol=5, fontsize=8, loc="lower center", framealpha=.9)

    rng = np.random.default_rng(4)
    for i,mode in enumerate(MODES):
        for truth,color,off,marker in [(False,"#2e7c89",-.14,"o"),(True,"#be663c",.14,"^")]:
            s = same_day[(same_day["mode"]==mode)&(same_day.different==truth)]
            ratio = s.score/np.maximum(s.threshold, 1e-9)
            day.scatter(i+off+rng.uniform(-.04,.04,len(s)), ratio, s=25, color=color, alpha=.78, marker=marker)
    day.axhline(1, color=".36", ls="--", lw=1)
    day.set(title="B  同日判断：水泵留一个距离", ylabel="测试配对差异 ÷ 训练阈值", yscale="log",
           xticks=range(len(MODES)), xticklabels=list(MODES))
    day.legend(handles=[Line2D([],[],marker="o",ls="",color="#2e7c89",label="同日"),
                        Line2D([],[],marker="^",ls="",color="#be663c",label="跨日")], fontsize=8)

    q = alert[alert.reviewed & alert["mode"].eq("other_setups")].sort_values(["name","ch"])
    for i,(m,color) in enumerate(zip(METRICS,colors)):
        out.barh(np.arange(len(q))+(i-1)*.22, abs(q[f"z_{m}"]), height=.19, color=color, label=m)
    out.axvline(ALERT_LIMIT, color=".36", ls="--", lw=1)
    out.set(title="C  已复看波形的异常案例", xlabel="与其他同日点位的标准化偏差（绝对值）", xscale="symlog",
            yticks=range(len(q)), yticklabels=[f"{r.name[8:14]} / CH{r.ch}" for r in q.itertuples()])
    out.invert_yaxis()
    out.legend(fontsize=8)
    for a in axes:
        a.grid(axis="x" if a is out else "y", alpha=.18)
        a.set_axisbelow(True)
    fig.suptitle("背景 M / A / W：能识别通道，不等于能识别日期或判定故障", fontweight="bold", fontsize=15)
    fig.savefig(OUT / "maw_audit.png", dpi=160)
    plt.close(fig)


def verify_candidate(f):
    target = "20261111100844.455689-1.tdms"
    row, = f[f.name.eq(target) & f.channel.eq(9)].itertuples()
    peers = f[f.group.eq(row.group) & f.channel.eq(9)]
    traces = {}
    for r in peers.itertuples():
        subpath = Path(str(r.path).split("水下信号探测\\", 1)[1])
        options = (Path(r.path), Path("D:/Lab/raw/透明器件") / subpath,
                   Path("E:/水下信号探测/透明器件") / subpath)
        tdms = next((p for p in options if p.is_file()), None)
        if tdms is None:
            print(f"Skipping raw verification: missing {r.name}")
            return
        with TdmsFile.open(tdms) as td:
            group, = td.groups()
            ch = group.channels()[8]
            if (td.file_status.incomplete_final_segment or
                    ch.properties["NI_ChannelName"] != "cDAQ9188-1B5105DMod3/ai0" or
                    not np.isclose(ch.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0)):
                raise ValueError(f"Unexpected raw metadata: {tdms}")
            x = ch[:SECONDS*FS]
        if len(x)!=SECONDS*FS or not np.isfinite(x).all():
            raise ValueError(f"Missing/nonfinite raw prefix: {tdms}")
        stats = WindowStats()
        stats.push(x)
        mean, rms = stats.result()
        replay = (mean.mean(), np.sqrt(np.mean(rms**2)+mean.var()), rms.std(ddof=1))
        np.testing.assert_allclose(replay, [r.M,r.A,r.W], rtol=1e-8, atol=1e-10)
        traces[r.name] = np.stack([mean,rms])

    plt.rcParams.update({"font.family":"Microsoft YaHei", "axes.unicode_minus":False})
    fig, axes = plt.subplots(2, 1, figsize=(9.4, 5.7), sharex=True, layout="constrained")
    t = (np.arange(SECONDS*FS//WINDOW)+.5)*WINDOW/FS
    other = np.stack([v for k,v in traces.items() if k!=target])
    for i, ax in enumerate(axes):
        for j, v in enumerate(other):
            ax.plot(t, v[i]*(1000 if i else 1), color=".6", lw=.8, alpha=.75,
                    label="同配置其他四份" if j==0 else None)
        ax.plot(t, traces[target][i]*(1000 if i else 1), color="#b24b38", lw=1.2, label="10:08:44")
        ax.grid(alpha=.18)
        ax.set_ylabel("窗内 RMS（mV）" if i else "窗均值（V）")
    axes[0].legend(loc="upper right", fontsize=9)
    axes[1].set_xlabel("采集时间（s）；每点为 0.1 s 原始采样统计")
    fig.suptitle("11.11 空桶 TC2 正北：CH9 告警的原样本复核", fontweight="bold", fontsize=15)
    fig.savefig(OUT / "candidate_ch9_raw_recheck.png", dpi=160)
    plt.close(fig)
    print("Raw verification: all five CH9 M/A/W triplets match the archive.")
    for k,v in traces.items():
        print(k, "mean span uV", np.ptp(v[0])*1e6, "W uV", v[1].std(ddof=1)*1e6,
              "RMS max time", t[np.argmax(v[1])])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    f = load()
    t, ids = identify(f)
    dates, day, common = date_matching(f)
    flags = anomalies(f)
    for name,d in [("channel_trials",t),("channel_summary",ids),("date_pairs",dates),
                   ("date_summary",day),("alerts",flags)]:
        save(name,d)
    (OUT / "date_common_channels.json").write_text(json.dumps(common), encoding="utf-8")
    plot(ids, dates, flags)
    print(ids.to_string(index=False),"\nDate common:",common,"\n",day.to_string(index=False))
    print(flags.groupby("mode").alarm.agg(["sum","size"]).to_string())
    print(flags[flags.reviewed][["mode","name","ch","M","A","W","alarm_features","z_M","z_A","z_W"]].to_string(index=False))
    verify_candidate(f)


if __name__ == "__main__":
    main()
