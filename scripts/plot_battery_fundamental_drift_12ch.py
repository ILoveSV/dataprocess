"""Overlay relative frequency tracks of 12 TC2 channels on acquisition clock time."""
import csv
import json
from datetime import datetime, timedelta, timezone

import numpy as np
from matplotlib import dates, ticker
from scipy import fft, signal
from nptdms import TdmsFile

from battery_comb_tracking import DT, HALF, measure, track
from plot_battery_three_channel_80s import BATTERY, FS, OUT, SECONDS, SOURCE, TAG
from shape_plots import plt

DEST=OUT/"frequency_drift"
REF_SECONDS=2
HKT=timezone(timedelta(hours=8))
ORDINARY=(1,2,3,4,5,6,7,9,10,12)
COLORS=("#705aa8","#4f7a25","#ae3c54","#11778e","#b06024","#3760af",
        "#5d7049","#d23125","#985b92","#367f74","#252529","#577a9b")
DASHES=("-","-","-","--","--",":",":","--","-.","-.","-.","--")


def track_line50(x):
    """Reuse the two-Hann-window phase estimator, but restrict search to 40–60 Hz."""
    pairs=x.reshape(-1,2,HALF)
    win=signal.windows.hann(HALF,sym=False)
    results=[]
    for data in np.array_split(pairs,20):
        spec=fft.rfft((data-data.mean(axis=-1,keepdims=True))*win,axis=-1,workers=2)
        power=(abs(spec)**2).sum(axis=1)
        bins=4+np.argmax(power[:,4:7],axis=1)
        f,_=measure(spec,bins,power)
        results.append(f)
    result=np.concatenate(results)
    assert np.all((result>=40)&(result<=60))
    return result


def read_tracks():
    meta=next(r for r in json.loads((BATTERY/"inventory.json").read_text("utf-8")) if r["tag"]==TAG)
    checks=next(r["qc"] for r in json.loads((BATTERY/"ch8_rms_stack/preflight.json").read_text("utf-8"))
                if r["tag"]==TAG)
    t=(np.arange(round(SECONDS/DT))+.5)*DT
    tables={}
    for ch in ORDINARY:
        with np.load(BATTERY/"comb_tracking/tracks"/f"{TAG}_ch{ch:02d}.npz") as z:
            np.testing.assert_allclose(z["t"][:len(t)],t,rtol=0,atol=1e-10)
            tables[ch]=z["f"][:len(t),0]

    with TdmsFile.open(SOURCE) as td:
        group,=td.groups()
        for ch in (8,11):
            channel=group.channels()[ch-1]; q=checks[ch-1]
            assert q["integrity_ok"] and q["time_compatible"] and not td.file_status.incomplete_final_segment
            assert channel.properties["NI_ChannelName"]==q["channel"] and len(channel)==q["samples"]
            assert str(channel.properties["wf_start_time"])==meta["stamp"]
            assert np.isclose(channel.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0)
            raw=channel[:SECONDS*FS]
            assert len(raw)==SECONDS*FS and np.isfinite(raw).all()
            if ch==8:
                tables[ch]=track_line50(raw)
            else:
                ts,freq,_=track(raw,7189,[1])
                np.testing.assert_allclose(ts,t,rtol=0,atol=1e-10)
                tables[ch]=freq[:,0]
            del raw
    start=datetime.fromisoformat(meta["stamp"]).replace(tzinfo=timezone.utc).astimezone(HKT)
    return start,t,np.column_stack([tables[ch] for ch in range(1,13)])


def plot(start,t,pct,ref):
    clock=[start+timedelta(seconds=float(s)) for s in t]
    left,right=start,start+timedelta(seconds=SECONDS)
    ordinary=pct[:,np.array(ORDINARY)-1]
    expand=np.ptp(pct)>2.5*np.ptp(ordinary)
    fig,axes=plt.subplots(2 if expand else 1,1,figsize=(14,8.3 if expand else 7.),
                          sharex=True,layout="constrained",squeeze=False)
    ax=axes[0,0]
    labels=[]
    for j,p in enumerate(pct.T):
        ch=j+1
        special=ch in (8,11)
        desc=(f"{ref[j]:.2f} Hz，50 Hz线" if ch==8 else
              f"{ref[j]/1e3:.3f} kHz，高RMS" if ch==11 else f"{ref[j]/1e3:.3f} kHz")
        line,=ax.plot(clock,p,color=COLORS[j],ls=DASHES[j],lw=1.55 if special else 1.0,
                      alpha=.94,label=f"CH{ch} · {desc}",zorder=5 if special else 3)
        labels.append(line)
    ax.axhline(0,color=".50",lw=.7,ls=":",zorder=2)
    ax.axvspan(left,left+timedelta(seconds=REF_SECONDS),color="#57777d",alpha=.1,lw=0,zorder=1)
    ax.set(xlim=(left,right),ylabel="相对起始频率（%）",title="12 道同轴叠加（含 CH8 的 50 Hz 谱线）")
    bottom=axes[-1,0]
    bottom.set_xlabel("实际采集时间（北京时间，UTC+8）")
    bottom.xaxis.set_major_locator(dates.SecondLocator(bysecond=range(0,60,10),tz=HKT))
    bottom.xaxis.set_major_formatter(dates.DateFormatter("%H:%M:%S",tz=HKT))
    ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("%.2f"))
    bottom.legend(handles=labels,loc="upper center",bbox_to_anchor=(.5,-.28 if expand else -.13),ncol=4,
                  fontsize=9,frameon=False)
    fig.suptitle("TC2 十二通道频率相对变化｜11 月 20 日独立空白的前 80 s\n"
                 "0.2 s 一点 · 各道用前 2 s 的基频中位数归零 · CH8 跟踪约 50 Hz 谱线",fontsize=15)
    # Enlarge the kHz tracks without covering any data in the main overlay.
    if expand:
        for ch in (*ORDINARY,11):
            j=ch-1
            bottom.plot(clock,pct[:,j],color=COLORS[j],ls=DASHES[j],lw=.92)
        bottom.axhline(0,color=".5",lw=.6,ls=":")
        bottom.axvspan(left,left+timedelta(seconds=REF_SECONDS),color="#57777d",alpha=.1,lw=0)
        bottom.set(title="kHz 基频放大（同一时间轴，不含 CH8）",ylabel="相对起始频率（%）")
        bottom.yaxis.set_major_formatter(ticker.FormatStrFormatter("%.3f"))
    fig.savefig(DEST/"frequency_change_12_channels.png",dpi=175); plt.close(fig)


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    plt.rcParams.update({"font.size":11,"axes.spines.top":False,"axes.spines.right":False})
    start,t,hz=read_tracks()
    ref=np.median(hz[t<REF_SECONDS],axis=0)
    pct=100*(hz-ref)/ref
    assert hz.shape==pct.shape==(400,12) and np.isfinite(pct).all()
    plot(start,t,pct,ref)
    with (DEST/"frequency_change_12_channels.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        w=csv.writer(fp)
        w.writerow(["clock_utc_plus8","relative_time_s","channel","frequency_hz","reference_hz","change_percent"])
        for i,second in enumerate(t):
            clock=(start+timedelta(seconds=float(second))).isoformat(timespec="milliseconds")
            w.writerows([clock,round(second,4),j+1,hz[i,j],ref[j],pct[i,j]] for j in range(12))
    with (DEST/"channel_reference_and_range.csv").open("w",encoding="utf-8-sig",newline="") as fp:
        w=csv.writer(fp); w.writerow(["channel","reference_hz","min_change_percent","max_change_percent","final_2s_median_change_percent"])
        for j in range(12):
            low,high,last=(pct[:,j].min(),pct[:,j].max(),np.median(pct[t>=SECONDS-2,j]))
            w.writerow([j+1,ref[j],low,high,last])
            print(f"CH{j+1}: fref {ref[j]:.4f} Hz, range {low:+.4f} to {high:+.4f}%, end {last:+.4f}%")


if __name__=="__main__":
    main()
