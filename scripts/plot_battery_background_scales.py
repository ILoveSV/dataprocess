"""Four time scales of the 2026-11-24 battery calibration blank, TC2 CH1."""
import csv
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from nptdms import TdmsFile

from battery_comb_tracking import track
from shape_plots import plt

BASE = Path(__file__).resolve().parents[1]
ARCHIVE = BASE / "analysis/smu_comprehensive_20261124/haishi_multichannel"
OUT = BASE / "analysis/battery_background_scales_20261124"
RAW = Path("E:/水下信号探测/海试样件")
TAGS = (
    "20261124163436.706280-1",
    "20261124163455.266401-1",
    "20261124163622.194694-1",
)
FS = 400_000
CH = "cDAQ9188-1B5105DMod1/ai0"


def aggregate(mean, variance, n):
    count = len(mean) // n
    means = mean[:count*n].reshape(count, n)
    variances = variance[:count*n].reshape(count, n)
    return means.mean(1), np.sqrt(variances.mean(1) + means.var(1))


def read_cache(tag):
    with np.load(ARCHIVE / "cache" / f"{tag}.npz") as data:
        mean = data["mean"][:, 0]
        variance = data["rms"][:, 0]**2
        psd = data["psd"][:, 0]
    meta = json.loads((ARCHIVE / "cache" / f"{tag}.json").read_text(encoding="utf-8"))
    qc = meta["qc"][0]
    assert qc["channel"] == CH and qc["integrity_ok"] and qc["time_compatible"]
    assert meta["detector"] == "TC2" and meta["condition"] == "空白背景"
    return meta, mean, variance, psd


def export_stats(records, windows):
    for name, rows in (("file_statistics.csv", records), ("window_statistics.csv", windows)):
        with (OUT/name).open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sources, records, windows = [], [], []
    reference = None
    for i, tag in enumerate(TAGS):
        meta, mean, var, psd = read_cache(tag)
        source, = RAW.rglob(f"{tag}.tdms")
        assert source.parent.name == meta["condition"] and source.stat().st_size == meta["bytes"]
        stamp = datetime.fromisoformat(meta["start"])
        if i == 0:
            first_stamp = stamp
        m100, r100 = aggregate(mean, var, 100)
        m1, r1 = aggregate(mean, var, 1000)
        if reference is None:
            reference = float(np.median(m100[20:120]))
        elapsed = (stamp-first_stamp).total_seconds()
        label = chr(ord("A")+i)
        for j, (m, r) in enumerate(zip(m100, r100)):
            windows.append(dict(file=label, width_s=.1, start_s=j/10, mean_v=m, rms_mv=r*1e3))
        for j, (m, r) in enumerate(zip(m1, r1)):
            windows.append(dict(file=label, width_s=1, start_s=j, mean_v=m, rms_mv=r*1e3))
        records.append(dict(file=label, source=source.as_posix(), channel=CH,
                            start_hkt=(stamp+timedelta(hours=8)).isoformat(),
                            elapsed_s=elapsed, duration_s=meta["duration_s"], samples=meta["n"],
                            window_start_s=2, window_end_s=12, windows=100, reference_v=reference,
                            median_mean_v=np.median(m100[20:120]),
                            median_mean_offset_uv=np.median(m100[20:120]-reference)*1e6,
                            mean_iqr_uv=np.ptp(np.quantile(m100[20:120],[.25,.75]))*1e6,
                            median_rms_mv=np.median(r100[20:120])*1e3,
                            rms_iqr_mv=np.ptp(np.quantile(r100[20:120],[.25,.75]))*1e3))
        sources.append((source, meta, (m100-reference)*1e6, r100*1e3, (m1-reference)*1e6, psd))

    source, meta, m100, r100, m1, psd = sources[0]
    t100 = (np.arange(len(m100))+.5)/10
    with TdmsFile.open(source) as td:
        group, = td.groups()
        raw_channel = group.channels()[0]
        assert raw_channel.properties["NI_ChannelName"] == CH and len(raw_channel) == meta["n"]
        assert np.isclose(raw_channel.properties["wf_increment"]*FS, 1)
        assert str(raw_channel.properties["wf_start_time"]) == meta["start"]
        anchor = (np.argmax(psd[510:610])+510)*10
        f_times, f, _ = track(raw_channel[:], anchor, [1])
        raw100 = raw_channel[5*FS:5*FS+FS//10]
        np.testing.assert_allclose((raw100.mean()-reference)*1e6, m100[50], rtol=0, atol=1e-6)
        np.testing.assert_allclose(raw100.std()*1e3, r100[50], rtol=0, atol=1e-9)

    native = (raw100[:FS//1000]-reference)*1e3
    tus = np.arange(len(native))*1e6/FS
    f_local = float(f[np.argmin(abs(f_times-5.1)), 0])
    period_us = 1e6/f_local
    peak_id = np.argmax(native[25:110])+25
    inset_id = (tus >= tus[peak_id]-30) & (tus <= tus[peak_id]+30)

    plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False})
    fig = plt.figure(figsize=(15.3, 10.6), layout="constrained")
    grid = fig.add_gridspec(2, 2, hspace=.20, wspace=.12)
    volts, rms, freq = "#116a77", "#a64d28", "#625481"

    a = grid[0, 0].subgridspec(2, 1, height_ratios=[2, 1], hspace=.06)
    ax = fig.add_subplot(a[0])
    ax.plot(tus, native, color=volts, lw=.95)
    ax.axvspan(tus[inset_id][0], tus[inset_id][-1], color=volts, alpha=.12, lw=0)
    ax.set(title="A  微秒至毫秒：原速周期波形", xlabel="从文件 A 的 5.000 s 起算（µs）",
           ylabel="相对工作点（mV）", xlim=(0,1000))
    ax.text(.02, .14, f"基频约 {f_local/1e3:.2f} kHz，周期约 {period_us:.0f} µs",
            transform=ax.transAxes, va="center", bbox={"facecolor":"white", "edgecolor":"none", "alpha":.9})
    inset = fig.add_subplot(a[1])
    inset.plot(tus[inset_id], native[inset_id], ".-", color=volts, lw=.8, ms=3)
    inset.set(ylabel="相对工作点（mV）", xlabel="阴影区放大（µs）· 每点间隔 2.5 µs")

    b = grid[0, 1].subgridspec(2, 1, hspace=.04)
    top = fig.add_subplot(b[0]); low = fig.add_subplot(b[1], sharex=top)
    use = (t100 >= 4.) & (t100 < 6.)
    for a, y, color in ((top,m100,volts),(low,r100,rms)):
        a.plot(t100[use], y[use], ".-", lw=1, ms=5, color=color)
        a.axvspan(5,5.1,color=volts,alpha=.13,lw=0)
    top.set(title="B  0.1 秒：局部均值和波动强度", ylabel="窗均值偏移（µV）")
    low.set(ylabel="窗内去均值 RMS（mV）", xlabel="文件 A 相对时间（s）", xlim=(4,6))
    top.tick_params(labelbottom=False)
    low.ticklabel_format(axis="y", style="plain", useOffset=False)
    low.text(.98,.95,"阴影：A 取自这个窗的前 1 ms",transform=low.transAxes,va="top",ha="right",
             bbox={"facecolor":"white","edgecolor":"none","alpha":.9},fontsize=9)

    c = grid[1, 0].subgridspec(2, 1, hspace=.04)
    top = fig.add_subplot(c[0]); low = fig.add_subplot(c[1], sharex=top)
    top.plot(t100, m100, color=volts, alpha=.35, lw=.8, label="0.1 s 均值")
    top.plot(np.arange(len(m1))+.5, m1, "o-", ms=3, lw=1.1, color=volts, label="1 s 均值")
    top.legend(loc="upper right", fontsize=9, frameon=False, ncol=2)
    top.set(title="C  数秒：工作点与基频的慢变轨迹",ylabel="均值偏移（µV）")
    top.tick_params(labelbottom=False)
    low.plot(f_times, f[:,0]/1000, color=freq, lw=1.2)
    low.set(ylabel="局部基频（kHz）", xlabel="文件 A 相对时间（s）", xlim=(0,meta["duration_s"]))
    low.ticklabel_format(axis="y", style="plain", useOffset=False)

    d = grid[1, 1].subgridspec(2, 1, hspace=.04)
    top = fig.add_subplot(d[0]); low = fig.add_subplot(d[1], sharex=top)
    elapsed = np.array([r["elapsed_s"]/60 for r in records])
    for a, j, color in ((top, 2, volts), (low, 3, rms)):
        a.boxplot([s[j][20:120] for s in sources], positions=elapsed, widths=.10,
                  manage_ticks=False, whis=(0,100),
                  boxprops={"color":color}, whiskerprops={"color":color},
                  capprops={"color":color}, medianprops={"color":color,"linewidth":2})
    top.set(title="D  跨文件／分钟：同机同道的背景分布\n每文件 [2, 12) s；100 个窗；须端为最小/最大",
            ylabel="窗均值偏移（µV）")
    top.tick_params(labelbottom=False)
    low.set(ylabel="窗内去均值 RMS（mV）", xlabel="距 A 开始的时间（min）",
            xlim=(-.14,1.92), xticks=elapsed,
            xticklabels=[f"{x:.2f}\n{r['file']} · {r['start_hkt'][11:19]}" for x,r in zip(elapsed,records)])
    low.ticklabel_format(axis="y", style="plain", useOffset=False)

    fig.suptitle(f"电池标定空白背景的四种时间尺度｜2026-11-24 · TC2 CH1 · 400 kSa/s\n"
                 f"电压统一参考 {reference:.6f} V（A 的 [2, 12) s 窗均值中位数）",
                 fontsize=16)
    fig.savefig(OUT/"background_four_scales.png",dpi=175)
    plt.close(fig)
    export_stats(records, windows)
    with (OUT/"frequency_track.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        writer=csv.writer(fp); writer.writerow(["time_s", "fundamental_hz"])
        writer.writerows(zip(f_times,f[:,0]))
    print(f"reference={reference:.9f} V, period={period_us:.2f} us, f={f_local:.3f} Hz")
    print(f"A 1s mean range={m1.min():.2f}..{m1.max():.2f} uV; f={f[0,0]:.2f} -> {f[-1,0]:.2f} Hz")
    for row in records:
        print(row)


if __name__ == "__main__":
    main()
