"""Compare cycle templates and excursion sequences in representative raw records."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from audit_intrinsic_waveform_fingerprint import center_frequency
from background_period_report import comb, peaks
from inspect_raw_excursions import channels, FS, ROOT, segment


OUT = ROOT / "analysis/time_structure_20261201"
BINS = 32
WINDOW = .1


def files():
    raw = Path("D:/Lab/raw")
    sea = pd.read_csv(ROOT / "analysis/sea_angle_20261130/inventory_qc.csv")
    for dev, beta, ch in [("TC1", 90, 12), ("TC2", 45, 9)]:
        q = sea[(sea.device == dev) & (sea.beta == beta) & (sea.distance == 1.6)]
        for blank, rows in q.groupby("blank"):
            for r in rows.itertuples():
                yield f"Sea {dev} CH{ch}", Path(r.path), dev, ch, [
                    ("pre", 1, 2.8), ("blank" if blank else "mid", 5.5, 7.7),
                    ("post", 10.5, 12.3)]
    batt = raw / "海试样件/TC2-电池电源标定"
    for c in (6, 8):
        yield f"Battery CH{c}", next(batt.rglob("20261120152806*.tdms")), "TC2", c, [
            ("state A", t+1, t+3) for t in (4.5, 14.6, 24.7)] + [
            ("state B", t+1, t+3) for t in (9.4, 19.5, 29.6)]
    pump = Path("E:/Lab/raw/9.21/111")
    for p in sorted(pump.glob("*.tdms")):
        for c in (4, 5):
            yield f"Pump CH{c}", p, "TC2", c, [
                ("pre", 12, 14), ("RUN", 49, 51), ("post", 105, 107)]
    events = pd.read_csv(ROOT / "experiments/202611_tank_e/array_events.csv")
    for _, group in events[events.group.str.contains("TC1") &
                            events.group.str.contains("15kv", case=False)].groupby("filename"):
        e = group.sort_values("score", ascending=False).iloc[0]
        t = e.t_s
        yield "Tank 15 kV CH2", raw / "透明器件" / e.path, "TC1", 2, [
            ("pre", t-.5, t-.1), ("event", t-.05, t+.05), ("post", t+.1, t+.5)]
    p = next((raw / "透明器件").rglob("20261115163417*.tdms"))
    for c in (1, 8):
        yield f"Tank 10 kV CH{c}", p, "TC2", c, [
            ("pre", 1, 3), ("mid", 5, 7), ("post", 14.2, 15.2)]
    for label, pattern in [("background", "20261124194217"), ("300 V first", "20261124194509"),
                           ("300 V second", "20261124194541"), ("700 V", "20261124194939")]:
        yield "SJQ CH5", next((raw/"sjq").rglob(pattern+"*.tdms")), "TC1", 5, [(label, 1, 3)]
    for part in ("bkg", "cp3000near"):
        p = next((Path("E:/Lab/raw/8.11.2") / part).rglob("*.tdms"))
        with channels(p) as c:
            device = {"1855C19": "TC1", "1B5105D": "TC2"}
            dev = next(v for k,v in device.items() if k in c[4].properties["NI_ChannelName"].upper())
        yield "Electrochem 8.11 CH5", p, dev, 5, [(part, t, t+1) for t in (2, 36, 41, 46, 51)]


def lag(x):
    return np.corrcoef(x[:-1], x[1:])[0, 1] if np.std(x) > 0 else np.nan


def cycle_stats(x, anchor, clean=None):
    first, second = np.split(np.arange(len(x)), 2)
    if clean is not None:
        first, second = first[clean[first]], second[clean[second]]
        if min(len(first),len(second)) < len(x)*.2:
            return {},None
    fit = x[:len(x)//2].copy()
    fit -= np.median(fit)
    if clean is not None:
        fit[~clean[:len(fit)]] = 0
    f = center_frequency(fit, anchor)
    time = np.arange(len(x))/FS
    carrier = np.exp(-2j*np.pi*f*time)
    coeff = np.dot(fit, carrier[:len(fit)]*np.hanning(len(fit)))
    def result_empty():
        return dict(f_hz=np.nan, template_r2=np.nan, phase_noise_ratio=np.nan,
                    area_nv_s=np.nan, energy_pv2_s=np.nan, area_lag1=np.nan,
                    energy_lag1=np.nan), None
    if abs(coeff)*4/len(fit) < 1e-4 or abs(f-anchor) > 145:
        return result_empty()
    phase = (time*f+np.angle(coeff)/(2*np.pi)) % 1
    grid = np.floor(BINS*phase).astype(int)
    def moments(ix):
        g = grid[ix]
        return (np.bincount(g, weights=x[ix], minlength=BINS) /
                np.bincount(g, minlength=BINS))
    template = moments(first)
    both = moments(np.arange(len(x)))
    sig = np.sqrt(np.bincount(grid, weights=(x-both[grid])**2, minlength=BINS) /
                  np.bincount(grid, minlength=BINS))
    r2 = 1-np.mean((x[second]-template[grid[second]])**2)/np.var(x[second])
    # Native samples only: keep complete cycles and use their actual sample counts.
    cuts = np.flatnonzero(np.diff(grid)<0)+1
    base = np.median(x)
    chunks = np.split(x-base,cuts)[1:-1]
    area = np.array([v.sum()/FS for v in chunks])
    eng = np.array([np.dot(v,v)/FS for v in chunks])
    valid = r2 >= .2
    return dict(f_hz=f if valid else np.nan, template_r2=r2,
                phase_noise_ratio=np.max(sig)/max(np.median(sig),1e-15),
                area_nv_s=np.median(area)*1e9 if valid else np.nan,
                energy_pv2_s=np.median(eng)*1e12 if valid else np.nan,
                area_lag1=lag(area) if valid else np.nan,
                energy_lag1=lag(eng) if valid else np.nan), (both-base, sig, eng, area, valid)


def excursions(x, baseline, fs=FS):
    for sign in (-1, 1):
        level = sign*(x-baseline)
        ix = np.flatnonzero(np.diff(np.r_[False,level>.5,False]))
        for a,b in zip(ix[::2],ix[1::2]):
            if a == 0 or b == len(x):
                continue
            yield a, b, sign, np.max(level[a:b])


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    bank = pd.read_csv(ROOT/"analysis/background_period_inventory/per_record_fundamentals.csv",dtype={"key":str})
    bank = bank[bank.verified & bank.frequency_hz.notna()]
    rows, ev, representatives, recovery = [], [], {}, []
    for name,p,dev,n,windows in files():
        ref = bank[(bank.ch==n)&(bank.detector==dev)]
        same = ref[ref.key.eq(p.name[:14])]
        anchor = (same if len(same) else ref).frequency_hz.median()
        with channels(p) as ch:
            c = ch[n-1]
            base = np.median(segment(c,1,1.1))
            ref_start = windows[0][1]
            refx = segment(c,ref_start,ref_start+.25)
            spectrum = abs(np.fft.rfft((refx-refx.mean())*np.hanning(len(refx))))**2
            combfit = comb(peaks(spectrum, FS/len(refx)))
            if n == 8:
                anchor = np.nan
            elif combfit is not None:
                anchor = combfit[1]
            for state,start,end in windows:
                stop = min(round(FS*end), len(c))
                s = round(FS*start)
                windowsize = round(FS*WINDOW)
                x = c[s:stop]
                if len(x) < windowsize:
                    continue
                meta = dict(case=name,file=p.name,device=dev,ch=n,state=state,start_s=start)
                last = {}
                local_events = []
                for a,b,sign,depth in sorted(excursions(x,base)):
                    local_events.append(dict(**meta,time_s=(s+a)/FS,sign=sign,width_us=(b-a)/FS*1e6,
                                              peak_v=depth,iei_ms=(a-last[sign])/FS*1000 if sign in last else np.nan))
                    last[sign] = a
                    if name.startswith("Tank 15") and state == "event" and sign < 0 and depth > 1:
                        ix = np.arange(-40,121)
                        recovery.append((ix, x[a+ix]-np.median(x[a-400:a-40])))
                ev.extend(local_events)
                for j in range(0,len(x)-windowsize+1,windowsize):
                    block = x[j:j+windowsize]
                    stats, data = cycle_stats(block,anchor) if np.isfinite(anchor) else ({},None)
                    if np.isfinite(anchor) and name.startswith("Sea") and state == "mid":
                        bad = np.abs(block-base)>.5
                        if bad.any():
                            from scipy.ndimage import maximum_filter1d
                            keep = ~maximum_filter1d(bad, size=2*round(FS/anchor)+1)
                            clean_stats,_ = cycle_stats(block,anchor,keep)
                            stats["masked_template_r2"] = clean_stats.get("template_r2",np.nan)
                            stats["kept_fraction"] = keep.mean()
                    rows.append(dict(**meta,time_s=(s+j)/FS,anchor_hz=anchor,
                                     mean_mv=(block.mean()-base)*1e3,rms_mv=block.std()*1e3,
                                     positive_pct=100*np.mean(block>base+.5),
                                     negative_pct=100*np.mean(block<base-.5),**stats))
                    if data is not None and j < 10*windowsize:
                        key = (name,state)
                        score = np.max(np.abs(block-base))
                        if key not in representatives or score > representatives[key][0]:
                            representatives[key] = (score,data)
    df, events = pd.DataFrame(rows), pd.DataFrame(ev)
    df.to_csv(OUT/"windows.csv",index=False,encoding="utf-8-sig")
    events.to_csv(OUT/"events.csv",index=False,encoding="utf-8-sig")
    cols = ["rms_mv","template_r2","f_hz","phase_noise_ratio","area_nv_s","energy_pv2_s",
            "energy_lag1","negative_pct","positive_pct"]
    byfile = df.groupby(["case","state","file"])[cols].median()
    summary = byfile.groupby(level=[0,1]).median()
    summary.to_csv(OUT/"summary.csv",encoding="utf-8-sig")
    if len(events):
        g = events.groupby(["case","state","sign"])
        g.agg(count=("width_us","size"), files=("file","nunique"), median_width_us=("width_us","median"),
              max_width_us=("width_us","max"), median_iei_ms=("iei_ms","median")).to_csv(
            OUT/"event_summary.csv",encoding="utf-8-sig")
    selected = [("Sea TC1 CH12","pre","mid"),("Sea TC2 CH9","pre","mid"),
                ("Battery CH6","state B","state A"),("Pump CH4","pre","post"),
                ("Tank 15 kV CH2","pre","post"),("SJQ CH5","background","700 V")]
    fig, ax = plt.subplots(len(selected),3,figsize=(12,14),layout="constrained")
    for i,(name,a,b) in enumerate(selected):
        for state in (a,b):
            if (name,state) not in representatives:
                continue
            _,(wave,noise,eng,area,valid) = representatives[(name,state)]
            ax[i,0].plot(np.arange(BINS)/BINS,1e3*wave,label=state)
            ax[i,1].plot(np.arange(BINS)/BINS,1e3*noise)
            if valid:
                ax[i,2].scatter(eng[:-1]*1e12,eng[1:]*1e12,s=3,alpha=.25)
        if ax[i,0].lines:
            ax[i,0].legend(fontsize=8)
        ax[i,0].set_title(name,loc="left")
        ax[i,0].set_ylabel("mV")
        ax[i,1].set_ylabel("mV")
    for axis,title in zip(ax[0],["Phase template", "Within-phase residual SD", "Cycle energy return map"]):
        axis.set_title(title,loc="right",fontsize=9)
    for axis,label in zip(ax[-1],["Cycle phase", "Cycle phase", "Energy at m (pV² s)"]):
        axis.set_xlabel(label)
    ax[-1,2].set_ylabel("Energy at m+1 (pV² s)")
    fig.savefig(OUT/"cycle_morphology.png",dpi=145)
    fig, ax = plt.subplots(1,2,figsize=(10.5,3.4),layout="constrained")
    for ix, y in recovery:
        ax[0].plot(ix/FS*1e6,y,alpha=.55)
    ax[0].set(xlabel="Time from first down crossing (us)",ylabel="V - local reference (V)",
              title="Tank 15 kV TC1 CH2: aligned events")
    for name in ["Sea TC1 CH12","Sea TC2 CH9","Pump CH4"]:
        e = events[(events.case==name)&events.state.isin(["RUN","mid"])]
        a = np.sort(e.width_us.to_numpy())
        ax[1].step(a,np.arange(1,len(a)+1)/len(a),label=name)
    ax[1].set(xscale="log",xlabel="Continuous excursion duration (us)",
              ylabel="Cumulative fraction",title="Selected negative excursion durations")
    ax[1].legend(fontsize=8)
    fig.savefig(OUT/"event_dynamics.png",dpi=155)
    print(summary.round(4).to_string())


if __name__ == "__main__":
    main()
