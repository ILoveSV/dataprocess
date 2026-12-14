"""TC2 channel 8: measured band RMS, without classification or inferred labels."""
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.signal import periodogram
from inspect_raw_excursions import FS, channels
from shape_plots import plt

ROOT = Path(__file__).resolve().parents[1]
META = ROOT / "experiments/20261112_pump"
OUT = ROOT / "analysis/pump_comb_audit_20261130"


def windows(path):
    with channels(path) as ch:
        x = ch[7]
        for t in range(len(x)//FS):
            v = x[t*FS:(t+1)*FS]
            f, p = periodogram(v, FS, window="hann")
            yield t, v.mean(), *(1e6*np.sqrt(p[abs(f-c)<=30].sum()) for c in (4000,12000))


def main(folder=None):
    states = pd.read_csv(META/"state_intervals.csv")
    fig, axes = plt.subplots(3, 1, figsize=(9,6), layout="constrained", sharex=True)
    rows = []
    for ax, case in zip(axes, ("2m1","3m1","4m1")):
        src = pd.read_csv(META/"inventory.csv").set_index("case").at[case,"source"]
        if folder is None:
            saved = pd.read_csv(OUT/"ch5_switch.csv")
            d = saved.loc[saved.case==case].copy()
        else:
            d = pd.DataFrame(windows(folder/case/Path(src).name),
                             columns=["t","mean_v","4k","12k"])
        d["case"] = case
        for r in states[states.case==case].itertuples():
            d.loc[(d.t>=r.start_s)&(d.t+1<=r.end_s),"state"] = r.state
            color = {"STOP":"#e3e6eb","RUN30":"#c9e9dd","RUN50":"#ffe3b4"}.get(r.state)
            if color:
                ax.axvspan(r.start_s, r.end_s, color=color, lw=0)
        rows.append(d)
        for col, color in [("4k","#225881"),("12k","#9c361f")]:
            ax.semilogy(d.t+.5, d[col], lw=1.25, color=color, label=col[:-1]+" kHz")
        ax.set_ylabel(case[0]+" m\nRMS (μV)")
        ax.set_xlim(0,130)
        ax.spines[["top","right"]].set_visible(False)
    axes[0].legend(loc="lower center", bbox_to_anchor=(.5,1), ncol=2, fontsize=9,
                   frameon=False)
    axes[-1].set_xlabel("采集时间 (s)")
    data = pd.concat(rows)
    if folder is not None:
        data.to_csv(OUT/"ch5_switch.csv", index=False, lineterminator="\n")
    print(data.groupby(["case","state"])[["4k","12k"]].median().round(2))
    fig.savefig(OUT/"ch5_switch.pdf")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv)>1 else None)
