"""PPT opening figure: raw repeats and aligned mean cycles, then long trends."""
import csv
from pathlib import Path

import numpy as np
from nptdms import TdmsFile
from scipy import optimize

from plot_battery_background_channels import frequency_from_train
from plot_battery_background_scales import CH, FS, OUT, read_cache
from shape_plots import plt

COLORS = {"A": "#126a77", "C": "#af542f"}
SAMPLE_S = 5
N_CYCLES = 80
PHASE = np.arange(256)/256
ENV_S = .05
PLOT_S = 15


def tables():
    with (OUT/"file_statistics.csv").open(encoding="utf-8-sig",newline="") as f:
        return {r["file"]: r for r in csv.DictReader(f)}


def write_rows(name,rows):
    with (OUT/name).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def read_one(row,reference):
    source=Path(row["source"])
    meta, *_ = read_cache(source.stem)
    assert source.stat().st_size == meta["bytes"]
    with TdmsFile.open(source) as td:
        group,=td.groups()
        ch=group.channels()[0]
        assert ch.properties["NI_ChannelName"]==CH and len(ch)==int(row["samples"])
        assert np.isclose(ch.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0)
        assert str(ch.properties["wf_start_time"])==meta["start"]
        voltage=ch[:PLOT_S*FS]
    assert len(voltage)==PLOT_S*FS and np.isfinite(voltage).all()
    n=round(ENV_S*FS)
    bins=voltage.reshape(-1,n)
    clip=voltage[SAMPLE_S*FS:SAMPLE_S*FS+FS//10]
    freq=frequency_from_train(clip)
    raw_mv=(clip-reference)*1000
    # Start at a reproducible steep positive edge; retain native sample spacing.
    edges=np.flatnonzero((raw_mv[:-1]<7)&(raw_mv[1:]>=7))+1
    start=int(edges[edges>=8][0])-8
    short=raw_mv[start:start+int(.0012*FS)]
    # Move each of 80 full cycles onto the same phase grid without scaling voltage.
    indices=start+(np.arange(N_CYCLES)[:,None]+PHASE)*FS/freq
    centered=(clip-clip.mean())*1000
    cycle=np.interp(indices,np.arange(len(clip)),centered).mean(axis=0)
    return dict(label=row["file"], clock=row["start_hkt"][11:19],freq=freq,
                raw_start_s=SAMPLE_S+start/FS, local_dc_v=clip.mean(), short=short, cycle=cycle,
                minima=(bins.min(1)-reference)*1000, maxima=(bins.max(1)-reference)*1000,
                means=(bins.mean(1)-reference)*1e6,
                rms=np.sqrt(np.mean(bins.var(1)))*1000)


def align(a,c):
    # Align one global phase shift only. Do not warp or rescale the shape.
    def cost(shift):
        return np.mean((a-np.interp(PHASE+shift,PHASE,c,period=1))**2)
    coarse=PHASE[np.argmin([cost(shift) for shift in PHASE])]
    fit=optimize.minimize_scalar(cost,bounds=(coarse-1/256,coarse+1/256),method="bounded")
    assert fit.success
    return np.interp(PHASE+fit.x,PHASE,c,period=1), (fit.x+.5)%1-.5


def write_ppt(a,c,aligned,dt_s):
    fig=plt.figure(figsize=(16,9))
    gs=fig.add_gridspec(2,2,left=.073,right=.966,bottom=.173,top=.785,
                        wspace=.25,hspace=.43,width_ratios=(1.04,1))
    fig.text(.073,.913,"背景信号的第一印象：可重复的周期波形",fontsize=30,color="#213032")
    fig.text(.075,.860,f"11 月 24 日电池标定空白背景  /  TC2 CH1  /  同一布置，间隔 {dt_s:.1f} s",
             fontsize=15,color="#4c5c5e")
    ylo=min(a["short"].min(),c["short"].min(),aligned.min(),a["cycle"].min())-1.4
    yhi=max(a["short"].max(),c["short"].max(),aligned.max(),a["cycle"].max())+6.3
    for j,record in enumerate((a,c)):
        ax=fig.add_subplot(gs[j,0])
        t_us=np.arange(len(record["short"]))*1e6/FS
        ax.plot(t_us,record["short"],lw=1.2,color=COLORS[record["label"]])
        is_early=j==0
        ax.set(title=("1   早期空白 A" if is_early else "2   晚期空白 C")+f"  ·  {record['clock']}  ·  1.2 ms 原速",
               ylabel="相对电压（mV）",xlim=(0,1200),ylim=(ylo,yhi),yticks=[-20,-10,0,10])
        if is_early:
            period=1e6/record["freq"]
            location=t_us[np.argmax(np.where((t_us>=350)&(t_us<=420),record["short"],-np.inf))]
            ax.annotate("",xy=(location+period,14.8),xytext=(location,14.8),
                        arrowprops={"arrowstyle":"<->","lw":1.1,"color":"#314647"})
            ax.text(location+period/2,15.3,f"约 {period:.0f} µs",ha="center",va="bottom",fontsize=10)
        else:
            ax.set_xlabel("相对片段起点（µs）")
    ax=fig.add_subplot(gs[:,1])
    ax.plot(np.r_[PHASE,1],np.r_[a["cycle"],a["cycle"][0]],color=COLORS["A"],lw=2.15,
            label=f"A · 周期 {1e6/a['freq']:.1f} µs")
    ax.plot(np.r_[PHASE,1],np.r_[aligned,aligned[0]],color=COLORS["C"],lw=1.65,ls="--",
            label=f"C · 周期 {1e6/c['freq']:.1f} µs")
    ax.set(title="3   早期与晚期的平均单周期",ylabel="相对各自工作点（mV）",
           xlabel="周期内相位（0–1）",xlim=(0,1),ylim=(ylo,yhi),yticks=[-20,-10,0,10])
    ax.legend(loc="lower right",frameon=False,fontsize=13)
    fig.text(.074,.085,"相隔约 105 秒，两段空白仍呈现相似的周期形状和幅值。",
             fontsize=17,color="#213032")
    fig.text(.074,.043,"左：400 kSa/s，原速同纵轴。右：各平均 80 个周期，只对齐相位，不归一化幅值。",
             fontsize=11,color="#4c5c5e")
    fig.savefig(OUT/"background_periodic_ppt.png",dpi=175)
    plt.close(fig)


def write_envelope(a,c,reference):
    t=(np.arange(len(a["minima"]))+.5)*ENV_S
    edges=np.arange(len(t)+1)*ENV_S
    ylo=min(a["minima"].min(),c["minima"].min())-2
    yhi=max(a["maxima"].max(),c["maxima"].max())+2
    fig,axes=plt.subplots(3,1,figsize=(16,9),sharex=True,layout="constrained",
                           gridspec_kw={"height_ratios":[1,1,.9]})
    for ax,r in zip(axes,(a,c)):
        label=r["label"]; color=COLORS[label]
        ax.stairs(r["maxima"],edges,baseline=r["minima"],fill=True,color=color,alpha=.27)
        for key in ("minima","maxima"):
            ax.stairs(r[key],edges,baseline=None,lw=.8,color=color)
        ax.set(title=f"空白 {label} · {r['clock']}：50 ms 原始最小值–最大值包络",
               ylim=(ylo,yhi),ylabel="相对参考（mV）")
        ax.axhline(0,color=".5",lw=.7)
    for r in (a,c):
        axes[2].plot(t,r["means"],lw=1,color=COLORS[r["label"]],label=f"空白 {r['label']}")
    axes[2].legend(loc="upper right",frameon=False,ncol=2)
    axes[2].axhline(0,color=".5",lw=.7)
    axes[2].set(title="50 ms 均值放大：毫伏级包络下的微伏级工作点变化",
                ylabel="相对参考（µV）",xlabel="各文件内时间（s）",xlim=(0,PLOT_S))
    fig.suptitle(f"较长时间对照｜同一 TC2 CH1 的两条空白背景\n"
                 f"两条都用 {reference:.6f} V 作参考，分别展示文件开头 15 s，不把两条拼成连续记录",fontsize=17)
    fig.savefig(OUT/"background_long_envelopes_ppt.png",dpi=165)
    plt.close(fig)


def main():
    plt.rcParams.update({"font.size":12,"axes.spines.top":False,"axes.spines.right":False,
                         "axes.titlelocation":"left"})
    source=tables()
    reference=float(source["A"]["reference_v"])
    assert reference==float(source["C"]["reference_v"])
    a,c=(read_one(source[label],reference) for label in ("A","C"))
    aligned,phase=align(a["cycle"],c["cycle"])
    write_ppt(a,c,aligned,float(source["C"]["elapsed_s"]))
    write_envelope(a,c,reference)
    write_rows("ppt_periodic_statistics.csv",[dict(file=r["label"],source=source[r["label"]]["source"],
        raw_start_s=r["raw_start_s"],raw_duration_ms=1.2,folded_cycles=N_CYCLES,
        fitted_frequency_hz=r["freq"],period_us=1e6/r["freq"],phase_shift_cycles=shift,
        template_peak_to_peak_mv=np.ptp(z),template_rms_mv=np.sqrt(np.mean(z*z)),
        raw_50ms_rms_pooled_mv=r["rms"],raw_50ms_mean_min_uv=np.min(r["means"]),
        raw_50ms_mean_max_uv=np.max(r["means"])) for r,z,shift in ((a,a["cycle"],0),(c,aligned,phase))])
    write_rows("ppt_periodic_templates.csv",[dict(phase=p,A_mv=x,C_mv=y) for p,x,y in zip(PHASE,a["cycle"],aligned)])
    write_rows("ppt_long_envelopes.csv",[dict(file=r["label"],start_s=i*ENV_S,window_s=ENV_S,
        min_offset_mv=x,max_offset_mv=y,mean_offset_uv=z) for r in (a,c) for i,(x,y,z) in
        enumerate(zip(r["minima"],r["maxima"],r["means"]))])
    print(f"Template correlation {np.corrcoef(a['cycle'],aligned)[0,1]:.5f}; phase shift {phase:.5f} cycles")
    for r in (a,c):
        print(r["label"],f"f = {r['freq']:.3f} Hz; pooled RMS = {r['rms']:.5f} mV; "
              f"50ms mean = {r['means'].min():.2f}..{r['means'].max():.2f} uV")


if __name__ == "__main__":
    main()
