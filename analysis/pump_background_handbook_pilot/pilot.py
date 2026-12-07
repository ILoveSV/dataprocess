"""Make the file-level M/A/W pilot; never pool distances or split files into repeats."""
from pathlib import Path
import json
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from nptdms import TdmsFile

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
RAW = Path(r"D:\Lab\raw\raw")
FS = 400000
WINDOW = FS // 10
may = pd.read_csv(ROOT / "analysis/mentor_aligned_raw_completion_v3/batch_20260512/file_features_dynamic_health.csv").set_index("source_filename")
nov = pd.read_csv(ROOT / "experiments/20261112_pump/inventory.csv").set_index("case")
rows = []
omitted = []


def measure(path, day, distance, duration, suspect):
    n = round(duration * FS)
    with TdmsFile.open(path) as f:
        group, = f.groups()
        channels = group.channels()
        assert len(channels) == 12
        data = np.empty((12, n))
        filled = 0
        for i, c in enumerate(channels):
            assert np.isclose(c.properties["wf_increment"] * FS, 1)
            assert c.properties["unit_string"].lower() == "volts"
            mod, ai = map(int, re.search(r"1B5105DMod(\d+)/ai(\d+)", c.properties["NI_ChannelName"]).groups())
            assert (mod-1)*4+ai == i
            assert len(c) >= n
        for chunk in f.data_chunks():
            count = min(len(chunk[group.name][channels[0].name]), n - filled)
            for i, c in enumerate(channels):
                data[i, filled:filled+count] = chunk[group.name][c.name][:count]
            filled += count
            if filled == n:
                break
        assert filled == n and n % WINDOW == 0
    data *= 1000
    for i, x in enumerate(data, 1):
        m, a = np.mean(x), np.std(x)
        w = np.std(x.reshape(-1, WINDOW).std(axis=1), ddof=1)
        reason = "record_QC" if i in suspect else ""
        if not np.all(np.isfinite([m, a, w])) or a == 0:
            reason = "nonfinite_or_flat"
        rows.append(dict(day=day, distance_m=distance, channel=i, file=path.name,
                         source=str(path), interval_s=f"0:{duration}", windows=n//WINDOW,
                         M=m, A=a, W=w, eligible=not reason, reason=reason))


for d in (2, 3, 5):
    files = sorted((RAW / "26.5.12" / f"{d}m0hz").glob("*.tdms"))
    assert len(files) == 40
    for p in files:
        rec = may.loc[p.name]
        if not np.isclose(rec.duration_s, 2.7):
            omitted.append((str(p), rec.duration_s, "short_terminal_volume"))
            continue
        measure(p, "05-12", d, 2.7, json.loads(rec.automatic_bad_channels_1based))
for d in (2, 3, 4):
    for case in (f"back{d}", f"{d}m1"):
        p, = (RAW / "11.12" / case).glob("*.tdms")
        measure(p, "11-12", d, 10, set(map(int, nov.loc[case, "suspect"].split(";"))))

df = pd.DataFrame(rows)
df.to_csv(OUT / "file_readings_mV.csv", index=False, encoding="utf-8-sig")
pd.DataFrame(omitted, columns=["source", "duration_s", "reason"]).to_csv(OUT / "omitted.csv", index=False)
summary = []
for (day,d,c), all_rows in df.groupby(["day","distance_m","channel"]):
    valid = all_rows[all_rows.eligible]
    for metric in ("M","A","W"):
        x = valid[metric]
        s = x.std(ddof=1)*1000
        summary.append(dict(day=day, distance_m=d, channel=c, metric=metric,
                            n_total=len(all_rows), n_valid=len(x), mean_mV=x.mean(),
                            descriptive_sd_uV=s, s1_uV=s if day=="11-12" else np.nan,
                            df1=len(x)-1 if day=="11-12" and len(x)>1 else np.nan,
                            s2_uV=np.nan, s3_uV=np.nan))
stats = pd.DataFrame(summary)
stats.to_csv(OUT / "summary.csv", index=False, encoding="utf-8-sig")
plt.rcParams.update({"font.family":"Microsoft YaHei", "axes.unicode_minus":False, "font.size":10})
colors = ["#007c83","#be6321","#6a54a3"]
labels = dict(M="M  背景均值", A="A  背景强度", W="W  强度起伏")
for day, distances in [("05-12",(2,3,5)), ("11-12",(2,3,4))]:
    fig, axs = plt.subplots(3,1,figsize=(10,7.5),sharex=True)
    is_may = day == "05-12"
    fig.suptitle("TC2 水泵停机背景  |  "+("5 月 12 日：同一次采集的分卷间波动" if is_may else "11 月 12 日：独立采集之间的短期重复性"),fontsize=16,y=.98)
    for ax,(metric,title) in zip(axs,labels.items()):
        for idx,d in enumerate(distances):
            sub=stats.query("day==@day and distance_m==@d and metric==@metric")
            ax.scatter(sub.channel+(idx-1)*.18,sub.descriptive_sd_uV,color=colors[idx],
                       marker=["o","s","^"][idx],label=f"{d} m",s=33)
        ax.set_title(title,loc="left",fontsize=11)
        ax.set_ylabel("文件间标准差 (µV)")
        ax.grid(axis="y",alpha=.25)
        ax.set_ylim(bottom=0)
    axs[0].legend(ncol=3, loc="upper right")
    axs[-1].set(xticks=range(1,13),xlabel="TC2 通道编号",xlim=(.4,12.6))
    fig.text(.09,.018,("每点：39 个等长 2.7 s 分卷；不代表 39 次独立重测。" if is_may else
                        "每点：同距离 2 次独立采集的前 10 s 停机段，只有 1 个自由度。")+"  W 窗长 0.1 s；缺点表示有效文件不足。",fontsize=9)
    fig.tight_layout(rect=(0,.045,1,.945))
    fig.savefig(OUT/("may_segments.png" if is_may else "nov_repeatability.png"),dpi=135)
    plt.close(fig)
print(stats.query("channel==1 and distance_m==3").to_string(index=False))
