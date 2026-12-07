"""Compare ordinary and special background channels and predict the CH1 periodic component."""
import csv

import numpy as np
from nptdms import TdmsFile
from scipy import optimize, stats

from plot_battery_background_scales import ARCHIVE, FS, OUT, RAW, TAGS
from shape_plots import draw_row, plt

COLORS = {1: "#116a77", 8: "#ad522e", 11: "#625481"}
NORMAL = [1, 2, 3, 4, 5, 6, 7, 9, 10, 12]
DIAG = [1, 8, 11]


def save_rows(name, rows):
    with (OUT/name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def moments(tag):
    with np.load(ARCHIVE/"cache"/f"{tag}.npz") as data:
        m, r, p = data["mean"], data["rms"], data["psd"]
    n = len(m)//100
    m, r = (x[:n*100].reshape(n, 100, 12) for x in (m, r))
    return m.mean(1), np.sqrt((r*r).mean(1)+m.var(1)), p


def phase_predict(train, test, frequency, bins=128):
    """Predict a following interval with the previous interval's folded waveform."""
    grid = (np.arange(bins)+.5)/bins
    phase = np.mod(np.arange(len(train)+len(test))*frequency/FS, 1)
    bin_id = np.minimum((phase[:len(train)]*bins).astype(int), bins-1)
    count = np.bincount(bin_id, minlength=bins)
    assert np.all(count>0)
    template = np.bincount(bin_id, weights=train-train.mean(), minlength=bins)/count
    return np.interp(phase[len(train):], grid, template, period=1)


def load_example(m, rms):
    path, = RAW.rglob(f"{TAGS[0]}.tdms")
    with TdmsFile.open(path) as f:
        group, = f.groups()
        raw = np.array([ch[5*FS:5*FS+FS//5] for ch in group.channels()])
    h = FS//10
    np.testing.assert_allclose(raw[:, :h].mean(1), m[50], atol=1e-10, rtol=0)
    np.testing.assert_allclose(raw[:, :h].std(1), rms[50], atol=1e-10, rtol=0)
    return raw


def channel_summary(all_m, all_r, spectra, raw):
    # One row per record/channel. Each centre summarizes 100 complete 100 ms windows.
    hz = np.arange(spectra[0].shape[0])*10
    use = (hz>=40)&(hz<=60)
    bands = ((20,100),(100,1000),(1000,20000),(20000,80000),(80000,200001))
    rows = []
    for m,r,psd,tag in zip(all_m,all_r,spectra,TAGS):
        for i in range(12):
            power = psd[:,i]
            row = dict(tag=tag, channel=i+1, kind="ordinary" if i+1 in NORMAL else "special",
                       median_working_point_v=np.median(m[20:120,i]),
                       median_within_100ms_rms_mv=1e3*np.median(r[20:120,i]),
                       strongest_bin_hz=int(hz[np.argmax(power[1:])+1]),
                       fraction_psd_40_60hz=float(power[use].sum()/power[1:].sum()))
            for lo,hi in bands:
                row[f"band_{lo}_{hi}_rms_mv"]=1e3*np.sqrt(power[(hz>=lo)&(hz<hi)].sum()*10)
            rows.append(row)
    save_rows("channel_background_statistics.csv",rows)
    examples = []
    for i, values in enumerate(raw[:, :FS//10]):
        examples.append(dict(tag=TAGS[0],channel=i+1,start_s=5.,window_s=.1,points=len(values),
                             skewness=stats.skew(values),excess_kurtosis=stats.kurtosis(values),
                             rms_mv=1e3*values.std()))
    save_rows("native_distribution_examples.csv",examples)


def figures(m, rms, psd, raw, all_m, all_r):
    fig, axes = plt.subplots(3, 6, figsize=(19,8.4), layout="constrained")
    for row,ch in zip(axes,DIAG):
        working = np.median(m[20:120,ch-1])
        level = np.median(rms[20:120,ch-1])*1000
        draw_row(row,m[:,ch-1]*1000,rms[:,ch-1]*1000,
                 f"CH{ch}｜{'普通' if ch==1 else '特殊'}\n工作点 {working:.3f} V", COLORS[ch], report=False)
        row[-1].ticklabel_format(axis="y", style="plain",useOffset=False)
        row[-1].set_title(f"⑥ 窗内去均值 RMS\n对照段中位 {level:.3f} mV")
    fig.suptitle("电池标定空白背景六联图｜11 月 24 日 TC2 · 文件 A · 全程 15.44 s · 0.1 s 不重叠窗",fontsize=16)
    fig.supxlabel("前五列描述 0.1 s 窗均值，各道分别居中；原速分布另见通道特性图。纵轴按各道自适应。")
    fig.savefig(OUT/"ordinary_special_sixplots.png",dpi=165)
    plt.close(fig)

    fig,ax = plt.subplots(2,2,figsize=(13.8,8.3),layout="constrained")
    j=np.arange(1,13)
    medians = [np.array([np.median(x[20:120],axis=0) for x in matrices])*scale
               for matrices,scale in ((all_m,1),(all_r,1000))]
    for a,v in zip(ax[0],medians):
        for ix,label in enumerate(("文件 A","文件 B","文件 C")):
            a.scatter(j+(ix-1)*.18,v[ix],s=28,marker=("o","s","^")[ix],
                      c=[COLORS.get(q,"#116a77") for q in j],label=label,alpha=.86)
        a.set(xticks=j,xlabel="TC2 通道号")
    ax[0,0].set(title="A  工作点：CH8 与普通通道不同",ylabel="0.1 s 窗均值的中位数（V）",ylim=(-.2,5.7))
    ax[0,1].set(title="B  波动强度：CH8、CH11 高于普通通道",ylabel="0.1 s 窗内 RMS 的中位数（mV）",ylim=(0,22))
    ax[0,0].legend(loc="lower left",ncol=3,fontsize=8,frameon=False)

    a=ax[1,0]
    x=raw[0,:FS//10]; x=(x-x.mean())*1000
    edges=np.linspace(x.min(),x.max(),101)
    a.hist(x,bins=edges,density=True,histtype="stepfilled",color=COLORS[1],alpha=.25,label="CH1 原速 40,000 点")
    grid=np.linspace(x.min(),x.max(),500)
    a.plot(grid,stats.norm.pdf(grid,scale=x.std()),"--",color="#a64d28",lw=1.5,label="同均值、同 RMS 的高斯参照")
    a.set(title="C  原速分布：同样的 RMS，不代表同样的形状",ylabel="概率密度（1/mV）",xlabel="相对这段均值的电压（mV）")
    a.legend(fontsize=9,frameon=False)

    a=ax[1,1]
    hz=np.arange(psd.shape[0])*10
    for ch in DIAG:
        a.semilogx(hz[2:]/1e3,10*np.log10(np.maximum(psd[2:,ch-1],1e-30)),
                   color=COLORS[ch],lw=.7,alpha=.86,label=f"CH{ch}")
    a.axvline(.05,color=".45",ls=":",lw=1)
    a.text(.05,.92," 50 Hz",transform=a.get_xaxis_transform(),fontsize=9,color=".33")
    a.set(title="D  全程平均功率谱：不同通道的能量分布",ylabel="PSD（dB re 1 V²/Hz）",xlabel="频率（kHz，对数轴）",xlim=(.02,200))
    a.legend(loc="lower left",fontsize=9,frameon=False,ncol=3)

    fig.suptitle("电池标定空白背景｜TC2 通道对照\nA、B：同批三条记录各取 2–12 s；C：文件 A 的 5.0–5.1 s；D：文件 A 全程",fontsize=15)
    fig.savefig(OUT/"background_channel_characteristics.png",dpi=170)
    plt.close(fig)


def frequency_from_train(train):
    # First find the coarse fundamental, then refine its Hann projection.
    t = np.arange(len(train))/FS
    windowed = (train-train.mean())*np.hanning(len(train))
    f = np.fft.rfftfreq(len(t),1/FS)
    select = (f>=5100)&(f<6100)
    coarse = f[select][np.argmax(abs(np.fft.rfft(windowed)[select]))]
    df = f[1]-f[0]
    fit = optimize.minimize_scalar(lambda nu: -abs(windowed@np.exp(-2j*np.pi*nu*t))**2,
                                  bounds=(coarse-df,coarse+df),method="bounded")
    assert fit.success
    return float(fit.x)


def periodic_example(raw):
    x = raw[0]
    h=FS//10
    frequency = frequency_from_train(x[:h])
    test=x[h:]-x[h:].mean()
    y=phase_predict(x[:h],x[h:],frequency)
    residual=test-y
    initial=float(np.sqrt(np.mean(test**2)))
    rest=float(np.sqrt(np.mean(residual**2)))
    explained=1-(rest/initial)**2
    save_rows("periodic_rms_example.csv",[dict(tag=TAGS[0],channel=1,frequency_hz=frequency,
        train_start_s=5.,test_start_s=5.1,window_s=.1,phase_bins=128,
        test_total_rms_mv=initial*1e3,test_residual_rms_mv=rest*1e3,test_fraction_explained=explained)])

    fig,ax=plt.subplots(2,1,figsize=(11.3,5.5),sharex=True,layout="constrained")
    n=FS//1000
    t=np.arange(n)*1e6/FS
    ax[0].plot(t,test[:n]*1000,color=COLORS[1],lw=1.15,label="原始电压（已去窗均值）")
    ax[0].plot(t,y[:n]*1000,color=COLORS[8],lw=.92,ls="--",label="由前一窗得到的周期模板")
    ax[0].set(ylabel="电压（mV）",title="留出窗内的首个 1 ms：原始点和模板预测")
    ax[0].legend(loc="lower left",frameon=False,ncol=2,fontsize=9)
    ax[1].plot(t,residual[:n]*1000,color="#625481",lw=.9,label="残差")
    ax[1].set(xlabel="自 5.1 s 起的相对时间（µs）",ylabel="残差（mV）",xlim=(0,1000),title="使用同一模板后的残差（不是白噪声测量）")
    fig.suptitle(f"CH1 周期结构能解释多少背景波动？\n完整 0.1 s 留出窗：RMS {initial*1000:.3f} → {rest*1000:.3f} mV；平方误差减少 {explained:.1%}",fontsize=14)
    fig.savefig(OUT/"background_periodic_rms_example.png",dpi=170)
    plt.close(fig)
    print(f"excess kurtosis: CH1={stats.kurtosis(raw[0,:h]):.3f}; {frequency:.2f} Hz; {initial*1000:.5f} -> {rest*1000:.5f} mV; explained {explained:.5f}")


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    all_m,all_r,spectra=zip(*(moments(tag) for tag in TAGS))
    m,r,psd = all_m[0], all_r[0], spectra[0]
    raw = load_example(m,r)
    channel_summary(all_m,all_r,spectra,raw)
    figures(m,r,psd,raw,all_m,all_r)
    periodic_example(raw)


if __name__ == "__main__":
    main()
