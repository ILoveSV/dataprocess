"""Display the 42.23 kHz result alongside unfiltered CH6 voltage and CH8 state."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile

from battery_20261120_stack import DEST as STACK, plt
from battery_comb_report import timing
from battery_reference_spectra import BANDS, DEST as REF, FS, OUT, REGIONS

DEST = OUT / "narrowband_response_summary"
TAG = "154256"
DOWN, UP, BG = "#157689", "#b35632", "#697177"


def voltage_envelope(source, n):
    width = FS // 5
    extrema = []
    with TdmsFile.open(source) as td:
        group, = td.groups()
        ch = group.channels()[5]
        assert len(ch)//width == n and np.isclose(ch.properties["wf_increment"] * FS,1)
        for i in range(0,n,20):
            raw = ch[i*width:min(n,i+20)*width].reshape(-1,width)
            extrema.append(np.column_stack((raw.min(axis=1),raw.max(axis=1))))
    return np.concatenate(extrema)


def plot():
    plt.rcParams.update({"font.family":"Microsoft YaHei", "axes.unicode_minus":False, "font.size":10,
                         "axes.spines.top":False, "axes.spines.right":False})
    metadata = json.loads((OUT/"inventory.json").read_text("utf-8"))
    row = next(r for r in metadata if r["tag"]==TAG)
    edges = pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    cycles = pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    specs, _, _ = timing(row, edges, cycles)
    with np.load(REF/"spectral_cache"/f"{TAG}.npz") as z:
        n = len(z["t"])//2
        t = z["t"][:2*n].reshape(n,2).mean(1)
        rms = np.sqrt(z["bandpower"][:2*n,5,1].reshape(n,2).mean(1))*1e6
        f, psd, source = z["f"], z["psd"][:,5], Path(str(z["source"]))
        assert source.stat().st_size == z["source_bytes"]
    bounds = voltage_envelope(source,n)
    with np.load(OUT/"cache"/f"{TAG}.npz") as z:
        ch8 = z["dc"][:,7] * 1e3
    effects = pd.read_csv(REF/"file_effects.csv",dtype={"tag":str})
    effects = effects[(effects.feature=="ch06_42k") & (effects.state=="active")].sort_values("tag")
    assert len(effects)==11 and (effects.delta_down_minus_up>0).all()
    d = effects.delta_down_minus_up.to_numpy()

    fig = plt.figure(figsize=(14,7.9),layout="constrained")
    gs = fig.add_gridspec(6,2,width_ratios=(1.7,1))
    raw_ax = fig.add_subplot(gs[:2,0])
    ref_ax = fig.add_subplot(gs[2:4,0],sharex=raw_ax)
    rms_ax = fig.add_subplot(gs[4:,0],sharex=raw_ax)
    spec_ax = fig.add_subplot(gs[:3,1])
    file_ax = fig.add_subplot(gs[3:,1])
    for ax in (raw_ax,ref_ax,rms_ax):
        for lo,hi,key in specs:
            if key=="down_plateau":
                ax.axvspan(lo,hi,color=DOWN,alpha=.12,lw=0)
        ax.grid(axis="y",alpha=.16)
    raw_ax.vlines(t,bounds[:,0],bounds[:,1],color="#60737f",lw=.42)
    raw_ax.set(title="A  CH6 原始电压｜每 0.2 s 保留最小值与最大值",ylabel="电压（V）")
    raw_ax.ticklabel_format(useOffset=False,axis="y")
    ref_ax.plot((np.arange(len(ch8))+.5)/10,ch8,color="#493e32",lw=1.1)
    ref_ax.set(title="B  CH8 电平｜通断状态参考",ylabel="100 ms 均值（mV）")
    rms_ax.plot(t,rms,color=DOWN,lw=1.35)
    rms_ax.set(title="C  CH6 窄带 RMS｜每 0.2 s 一点，仅用 CH6",ylabel="带内 RMS（µV）",
               xlabel="文件内时间（s）｜154256：先循环，后背景",xlim=(0,row["duration_s"]))
    for ax in (raw_ax,ref_ax):
        ax.tick_params(labelbottom=False)
    rms_ax.set_ylim(0,max(13.5,rms.max()*1.06))

    b0,b1 = BANDS[1]
    use = (f>=42100)&(f<=42360)
    spec_ax.axvspan(b0/1000,b1/1000,color=DOWN,alpha=.12,lw=0)
    spec_ax.axvline(42.23,color="#999999",lw=.7,ls=":")
    for state,color,label in [("bg",BG,"背景"),("up",UP,"CH8 上跳后"),("down",DOWN,"CH8 下跳后")]:
        spec_ax.plot(f[use]/1000,10*np.log10(psd[REGIONS.index(state),use]),color=color,lw=1.35,label=label)
    spec_ax.set(title="D  同一记录 CH6 的局部功率谱",xlabel="频率（kHz）",ylabel="PSD（dB re 1 V²/Hz）",
                xticks=[42.10,42.16,42.23,42.30,42.36],xlim=(42.10,42.36))
    spec_ax.legend(loc="upper right",frameon=False,fontsize=8)
    spec_ax.grid(axis="y",alpha=.16)

    j = np.arange(len(d))
    file_ax.hlines(j,0,d,color="#c1ced0",lw=1)
    file_ax.scatter(d,j,c=np.where(effects.orientation.eq("side"),UP,DOWN),s=19,zorder=3)
    file_ax.axvline(np.median(d),color=DOWN,ls="--",lw=1)
    file_ax.set(title=f"E  逐文件平台差｜11/11 同向，中位 +{np.median(d):.2f} dB",
                xlabel="下跳后 − 上跳后（dB）",xlim=(0,9),yticks=j,yticklabels=effects.tag)
    file_ax.tick_params(axis="y",labelsize=8)
    file_ax.invert_yaxis()
    file_ax.grid(axis="x",alpha=.15)
    fig.suptitle("电池标定｜42.23 kHz 窄带提取让 CH6 的微伏级变化显现",fontsize=18)
    fig.supxlabel("A–C 同一时间轴，浅蓝为 CH8 下跳后稳定平台；D 浅蓝为积分频带；E 蓝点：正面，橙点：侧面。",fontsize=9)
    fig.savefig(DEST/"battery_ch06_narrowband_result.png",dpi=180)
    plt.close(fig)
    pd.DataFrame(dict(time_s=t,ch06_raw_min_v=bounds[:,0],ch06_raw_max_v=bounds[:,1],ch06_band_rms_uv=rms)).to_csv(
        DEST/"154256_ch06_display.csv",index=False,encoding="utf-8-sig")


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    plot()


if __name__ == "__main__":
    main()
