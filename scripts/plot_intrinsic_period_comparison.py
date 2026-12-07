"""Compare raw channel cycles and a same-file battery plateau control."""

import json

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy.optimize import minimize_scalar

from battery_20261120_stack import DEST as STACK
from battery_comb_report import timing
from battery_comb_tracking import DEST as TRACKS, OUT as BATTERY, DT
from plot_battery_background_channels import phase_predict
from plot_battery_background_raw_scales import SOURCE
from plot_battery_background_scales import FS, OUT
from shape_plots import plt


DEST = OUT/"intrinsic_period_comparison"
PHASE = np.arange(256)/256
CHANNELS = {1:(5100,6100),4:(4200,5100),5:(7600,8750)}
COLORS = ("#126d79","#a45334","#665284")
TAG = "154256"


def raw_cycle(x,bounds):
    train,test = np.split(x,2)
    t = np.arange(len(train))/FS
    w = (train-train.mean())*np.hanning(len(train))
    f = np.fft.rfftfreq(len(train),1/FS)
    seek = (f>=bounds[0])&(f<=bounds[1])
    coarse = f[seek][abs(np.fft.rfft(w)[seek]).argmax()]
    objective = lambda nu: -abs(w@np.exp(-2j*np.pi*nu*t))**2
    result = minimize_scalar(objective,bounds=(coarse-10,coarse+10),method="bounded")
    assert result.success
    freq = result.x
    phase = np.angle(w@np.exp(-2j*np.pi*freq*t))/(2*np.pi)
    idx = (np.arange(1,81)[:,None]+PHASE-phase)*FS/freq
    z = train-train.mean()
    template = np.interp(idx,np.arange(len(z)),z).mean(0)*1e3
    raw = (test-test.mean())*1e3
    residual = raw-phase_predict(train,test,freq)*1e3
    total = np.mean(raw**2)
    return freq,template,z[:round(FS*.0012)]*1e3,np.sqrt(total),np.sqrt(np.mean(residual**2))


def state_templates():
    inv = json.loads((BATTERY/"inventory.json").read_text("utf-8"))
    row = next(r for r in inv if r["tag"]==TAG)
    edges = pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    cycles = pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    specs,_,_ = timing(row,edges,cycles)
    with np.load(TRACKS/"tracks"/f"{TAG}_ch06.npz") as z:
        t,f,c,h = (z[k] for k in ("t","f","c","h"))
    basis = np.exp(2j*np.pi*PHASE[:,None]*h)
    result = []
    for label in ("background","down_plateau","up_plateau"):
        mask = np.zeros(len(t),bool)
        for a,b,key in specs:
            if key==label:
                mask |= (t-DT/2>=a-1e-9)&(t+DT/2<=b+1e-9)
        mean = c[mask].mean(0)
        result.append((label,np.median(f[mask,0]),(basis@mean).real*1e3))
    return result


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    with TdmsFile.open(SOURCE) as td:
        g,=td.groups()
        channels = g.channels()
        assert len(channels)==12 and not td.file_status.incomplete_final_segment
        data = {}
        for ch,b in CHANNELS.items():
            c = channels[ch-1]
            assert np.isclose(c.properties["wf_increment"]*FS,1)
            data[ch] = raw_cycle(c[5*FS:5*FS+FS//5],b)
    states = state_templates()
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,
                         "axes.spines.top":False,"axes.spines.right":False,"font.size":10})
    fig = plt.figure(figsize=(14.2,7.1),layout="constrained")
    gs = fig.add_gridspec(6,2)
    raw = [fig.add_subplot(gs[:2,0])]
    raw += [fig.add_subplot(gs[k:k+2,0],sharex=raw[0],sharey=raw[0]) for k in (2,4)]
    folded = fig.add_subplot(gs[:3,1])
    state = fig.add_subplot(gs[3:,1],sharex=folded)
    rows = []
    for ax,(ch,(f,y,r,rms,res)),color in zip(raw,data.items(),COLORS):
        name = f"CH{ch} · {f/1000:.3f} kHz · {1e6/f:.1f} µs"
        ax.plot(np.arange(len(r))*1e6/FS,r,color=color,lw=.8)
        ax.set(title=name,ylabel="电压（mV）",xlim=(0,1200))
        folded.plot(PHASE,y,color=color,lw=1.2,label=f"CH{ch}")
        rows.append(dict(channel=ch,f_hz=f,period_us=1e6/f,template_pp_mv=np.ptp(y),
                         template_rms_mv=np.sqrt(np.mean(y**2)),raw_holdout_rms_mv=rms,
                         residual_holdout_rms_mv=res,variance_explained=1-(res/rms)**2))
    for ax in raw[:-1]:
        ax.tick_params(labelbottom=False)
    raw[-1].set_xlabel("片段内时间（µs）")
    folded.set(title="同一空白记录：各道叠成一个周期",ylabel="电压（mV）")
    folded.legend(frameon=False,ncol=3,fontsize=9)
    for (_,f,y),label,color,ls in zip(states,("背景","下跳后","上跳后"),("#74736d","#157a8f","#ae5633"),("-","--",":")):
        state.plot(PHASE,y,color=color,lw=1.4,ls=ls,label=label)
    state.set(title="11.20 同一 CH6：背景与两个循环平台的谐波重建",xlabel="周期内相位（0–1）",ylabel="电压（mV）",xlim=(0,1))
    state.legend(frameon=False,ncol=3,fontsize=9)
    for ax in (*raw,folded,state):
        ax.grid(alpha=.18)
    fig.suptitle("177.2 µs 是单道示例｜同一记录内，各道重复周期与波形可不同",fontsize=16)
    fig.supxlabel("左及右上：11.24 TC2 空白 163436，原速片段已去局部均值，80 周期叠加不缩放幅值；右下：154256。",fontsize=9)
    fig.savefig(DEST/"intrinsic_period_comparison.png",dpi=175)
    plt.close(fig)
    table = pd.DataFrame(rows)
    table.to_csv(DEST/"same_blank_channel_comparison.csv",index=False,encoding="utf-8-sig")
    print(table.round(5).to_string(index=False))
    print([(key,round(f,4)) for key,f,_ in states])
    print("A/C template correlation",pd.read_csv(OUT/"ppt_periodic_templates.csv")[["A_mv","C_mv"]].corr().iloc[0,1])


if __name__=="__main__":
    main()
