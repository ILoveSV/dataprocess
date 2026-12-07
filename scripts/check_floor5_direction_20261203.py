"""Check whether amplitude-normalized spatial patterns transfer to moving runs."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from compare_floor5_20261203 import OUT, load, pairs, timecurves


CHANNELS = {
    "TC1": [i for i in range(1, 13) if i != 8],
    "TC2": [i for i in range(1, 13) if i not in (8, 11)],
}


def signal(frame, device):
    p = frame.pivot(index="t", columns="ch", values="line")
    db = 20 * np.log10(p[CHANNELS[device]])
    return p, db.sub(db.median(axis=1), axis=0)


def side_score(q, templates):
    def distance(side):
        return np.min([np.mean(abs(q - v), axis=-1)
                       for k, v in templates.items() if np.sign(k) == side], axis=0)
    return distance(-1) - distance(1)


def make_templates(x, y):
    return {k: np.median(x[y == k], axis=0) for k in np.unique(y) if k != 0}


def ratio_summary(a, b):
    x, y, _ = timecurves(a, b)
    p = x[x.ch.eq(6)].set_index("t").line
    q = y[y.ch.eq(8)].set_index("t").line
    t = q.index[(q.index >= p.index.min()) & (q.index <= p.index.max())]
    ratio = pd.Series(np.interp(t, p.index, 20*np.log10(p)) - 20*np.log10(q.loc[t]), index=t)
    inward = not a.label.startswith("0>")
    for shift in (0, 1, 2):
        begin = ratio.loc[t.min()+1+shift:t.min()+4+shift].median()
        end = ratio.loc[t.max()-4-shift:t.max()-1-shift].median()
        yield (a.kind, a.label, a.file, b.file, shift, begin, end,
               begin if inward else end, end if inward else begin)


def static(records, device):
    data = []
    labels = []
    for r in records[records.kind.eq("static") & records.device.eq(device)].itertuples():
        _, q = signal(load(r), device)
        data.append([q.loc[1:3].median(), q.loc[5.6:7.6].median()])
        labels.append(int(r.label[:-1]))
    x, y = np.array(data), np.array(labels)
    rows = []
    for j, region in enumerate(("pre", "on")):
        for i, k in enumerate(y):
            if not k:
                continue
            keep = np.arange(len(y)) != i
            s = side_score(x[i, j], make_templates(x[keep, j], y[keep]))
            rows.append((device, region, k, s, np.sign(s) == np.sign(k)))
    return make_templates(x[:, 1], y), rows


def main():
    inv = pd.read_csv(OUT / "inventory.csv", parse_dates=["start"])
    inv = inv[inv.session.eq("PM20")]
    models, result, control = {}, [], []
    for dev in CHANNELS:
        models[dev], rows = static(inv, dev)
        control.extend(rows)
    fixed = pd.DataFrame(control, columns=["device", "region", "x", "score", "correct"])
    fixed.to_csv(OUT / "direction_fixed.csv", index=False)
    print(fixed.groupby(["device", "region"]).correct.agg(["sum", "count"]))
    print(fixed.groupby(["device", "region", "x"]).correct.sum().to_string())
    m = inv[inv.kind.eq("continuous") | (inv.kind.eq("background")
            & inv.label.str.contains(">", regex=False))]
    fig, axes = plt.subplots(4, 2, figsize=(12, 10), layout="constrained", sharey=True)
    for idx, (a, b) in enumerate(pairs(m[m.kind.eq("continuous")])):
        ax = axes.flat[idx]
        x, y, _ = timecurves(a, b)
        for z, r, color in ((x, a, "#246e98"), (y, b, "#b05c33")):
            _, q = signal(z, r.device)
            s = pd.Series(side_score(q.to_numpy(), models[r.device]), index=q.index)
            s = s.rolling(11, center=True, min_periods=3).median()
            ax.plot(s.index, s, color=color, label=r.device)
            t0 = z.t.min() - .05
            endpoint = s.loc[t0 + 3:t0 + 6] if not r.label.startswith("0>") else s.loc[s.index.max()-4:s.index.max()-1]
            result.append((r.kind, r.device, r.file, r.label, endpoint.median()))
        ax.axhline(0, color=".45", lw=.8)
        ax.set(title=f"{a.label} m | {b.file[8:14]}", xlabel="Time on TC2 clock (s)",
               ylabel="Left / right score (dB)")
        ax.grid(alpha=.2)
    for r in m[m.kind.eq("background")].itertuples():
        _, q = signal(load(r), r.device)
        s = pd.Series(side_score(q.to_numpy(), models[r.device]), index=q.index)
        s = s.rolling(11, center=True, min_periods=3).median()
        endpoint = s.loc[3:6] if not r.label.startswith("0>") else s.loc[s.index.max()-4:s.index.max()-1]
        result.append((r.kind, r.device, r.file, r.label, endpoint.median()))
    axes.flat[0].legend()
    fig.suptitle("Fixed-position spatial patterns applied to whole moving runs (positive = right)")
    fig.savefig(OUT / "direction_spatial_patterns.png", dpi=150)
    z = pd.DataFrame(result, columns=["kind", "device", "file", "path", "outer_score"])
    z.to_csv(OUT / "direction_moving.csv", index=False)
    print(z.round(2).to_string(index=False))
    cross = pd.DataFrame([v for a, b in pairs(m) for v in ratio_summary(a, b)],
                         columns=["kind", "path", "tc1", "tc2", "window_shift_s",
                                  "begin_db", "end_db", "outer_db", "center_db"])
    cross.to_csv(OUT / "direction_receiver_ratio.csv", index=False)
    print(cross.drop(columns=["tc1", "tc2"]).round(2).to_string(index=False))
    fig, ax = plt.subplots(figsize=(8, 4.3), layout="constrained")
    for i, path in enumerate(("-3>0", "0>-3", "3>0", "0>3")):
        q = cross[cross.path.eq(path) & cross.window_shift_s.eq(0)]
        for j, (kind, c) in enumerate((("continuous", "#246e98"), ("background", "#707070"))):
            v = q[q.kind.eq(kind)]
            ax.scatter(np.full(len(v), i + .16*j), v.outer_db, color=c,
                       label=kind if i == 0 else None, alpha=.83)
    ax.set(xticks=range(4), xticklabels=["-3 to 0", "0 to -3", "+3 to 0", "0 to +3"],
           xlabel="Recorded lateral path (m)", ylabel="TC1 CH6 / TC2 CH8 (dB)",
           title="42.20-42.26 kHz receiver ratio at nominal outer end")
    ax.legend()
    ax.grid(axis="y", alpha=.22)
    fig.savefig(OUT / "direction_receiver_ratio.png", dpi=160)


if __name__ == "__main__":
    main()
