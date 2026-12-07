"""Held-out cycle models, repeated event shapes, and phase continuity audit."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.ndimage import maximum_filter1d
from scipy.optimize import minimize_scalar

from audit_intrinsic_waveform_fingerprint import center_frequency
from background_period_report import comb, peaks
from inspect_raw_excursions import FS, ROOT, channels, segment

OUT = ROOT / "analysis/response_dynamics_20261201"
K = np.arange(1, 13)


def tank_path(filename):
    path, = Path("D:/Lab/raw").rglob(filename)
    return path


def spectrum_frequency(x):
    p = abs(np.fft.rfft((x-np.median(x))*np.hanning(len(x))))**2
    found = comb(peaks(p, FS/len(x)))
    return found[1] if found else np.nan


def wave(phase):
    z = np.exp(2j*np.pi*phase[:, None]*K)
    return np.column_stack((z.real, z.imag))


def phase_at(x, t, f):
    return np.angle(np.sum((x-np.mean(x))*np.exp(-2j*np.pi*f*t)))/(2*np.pi)


def affine(x, y):
    x0 = x-x.mean()
    a = float(np.sum(x0*(y-y.mean()))/max(np.sum(x0*x0), 1e-20))
    return y.mean()-a*x.mean(), a


def ladder(x, f_anchor, template, offset, threshold):
    n = len(x)
    t = np.arange(n)/FS
    keep = np.ones(n,dtype=bool)
    if np.isfinite(threshold):
        bad = abs(x-offset)>threshold
        keep = ~maximum_filter1d(bad, size=2*round(FS/f_anchor)+1)
    tr = np.flatnonzero(keep[:n//2])
    te = np.flatnonzero(keep[n//2:])+n//2
    if min(len(tr),len(te))<n*.20:
        return None
    # Use training only for the local tempo and the seed phase.
    fit = x[:n//2].copy()
    fit -= np.median(fit)
    fit[~keep[:n//2]] = 0
    f = center_frequency(fit, f_anchor)
    seed = tr[:round(FS*.002)]
    phi = phase_at(x[seed], t[seed], f)
    w = wave(t*f+phi)
    g = np.sum(w*template, axis=1)
    b1 = (x[tr]-g[tr]).mean()
    b2,a2 = affine(g[tr],x[tr])
    # Rotation of Fourier coefficients is equivalent to a phase shift of g.
    c = template[:len(K)]-1j*template[len(K):]
    def shift(p):
        cc = c*np.exp(2j*np.pi*p*K)
        return np.r_[cc.real,-cc.imag]
    def err(p):
        q = (w[tr]*shift(p)).sum(axis=1)
        b,a = affine(q,x[tr])
        return np.mean((x[tr]-b-a*q)**2)
    grid = np.arange(24)/24
    p0 = grid[np.argmin([err(p) for p in grid])]
    p = minimize_scalar(err,bounds=(p0-1/24,p0+1/24),method="bounded").x
    q = (w*shift(p)).sum(axis=1)
    b3,a3 = affine(q[tr],x[tr])
    # M4: free same-order Fourier coefficients, not an event-specific curve.
    design = np.column_stack((np.ones(n),w))
    free = np.linalg.lstsq(design[tr],x[tr],rcond=None)[0]
    pred = [offset+g[te],b1+g[te],b2+a2*g[te],b3+a3*q[te],design[te]@free]
    y = x[te]
    residual = y-pred[3]
    paired = np.diff(te)==1
    lag1 = (np.corrcoef(residual[:-1][paired],residual[1:][paired])[0,1]
            if paired.sum()>2 else np.nan)
    energy = residual**2
    top_count = max(1,len(energy)//100)
    top_energy = np.partition(energy,-top_count)[-top_count:].sum()/max(energy.sum(),1e-30)
    return dict(zip([f"M{i}" for i in range(5)],
                    [1-np.mean((y-p)**2)/np.var(y) for p in pred]),
                test_rms_mv=y.std()*1e3, test_retained=len(te)/(n/2),
                shift_cycles=(p+.5)%1-.5, amplitude=a3,
                residual_lag1=lag1,residual_top1_energy=top_energy)


def sea():
    inv = pd.read_csv(ROOT/"analysis/sea_angle_20261130/inventory_qc.csv")
    for dev,beta,num in [("TC1",90,12),("TC2",45,9)]:
        files = inv[(inv.device==dev)&(inv.beta==beta)&(inv.distance==1.6)]
        for r in files.itertuples():
            with channels(r.path) as ch:
                c = ch[num-1]
                ref = segment(c,1,1.25)
                f = spectrum_frequency(ref)
                offset = np.mean(ref)
                t = np.arange(len(ref))/FS
                f = center_frequency(ref,f)
                p = phase_at(ref,t,f)
                w = wave(t*f+p)
                template = np.linalg.lstsq(w,ref-offset,rcond=None)[0]
                for state,a,b in [("pre",1.5,2.5),("blank" if r.blank else "mid",5.5,7.5),
                                  ("post",10.5,11.5)]:
                    for s in np.arange(a,b-.001,.1):
                        x = segment(c,s,s+.05)
                        for threshold in (np.inf,.5,.1):
                            if state!="mid" and np.isfinite(threshold):
                                continue
                            m = ladder(x,f,template,offset,threshold)
                            if m:
                                yield dict(ch=f"CH{num}",file=r.tag,state=state,t=s,
                                           threshold=threshold,**m)


def cycle_fit(x, t, f):
    def loss(freq):
        z = (x-x.mean())*np.hanning(len(x))
        return -abs(np.sum(z*np.exp(-2j*np.pi*freq*t)))**2
    ff = minimize_scalar(loss,bounds=(f-70,f+70),method="bounded").x
    return ff, phase_at(x,t,ff)


def tank():
    d = pd.read_csv(ROOT/"experiments/202611_tank_e/array_events.csv")
    d = d[d.group.str.contains("TC1")&d.group.str.contains("15kv",case=False)]
    ev, ph, trace = [], [], []
    for file,g in d.groupby("filename"):
        e = g.sort_values("score").iloc[-1]
        with channels(tank_path(file)) as ch:
            k0 = round(e.t_s*FS)
            for i in (1,2,3,4,5,6,7,9,10,11,12):
                c = ch[i-1]
                event = c[k0-800:k0+800]
                k = k0-800+np.argmax(abs(np.diff(event)))+1
                base = np.median(c[k-400:k-80])
                ix = np.arange(-16,81)
                y = c[k+ix[0]:k+ix[-1]+1]-base
                peak = y[np.argmax(abs(y))]
                if abs(peak)<1 or abs(k-k0)>400:
                    continue
                mask = np.sign(peak)*y>.5
                width = 0
                censored = False
                first = np.argmax(abs(y))
                if mask[first]:
                    left,right = first,first
                    while left and mask[left-1]: left -= 1
                    while right+1<len(mask) and mask[right+1]: right += 1
                    width = (right-left+1)/FS*1e6
                    censored = left==0 or right==len(mask)-1
                trace.append(y/peak)
                ev.append(dict(file=file,ch=i,peak_v=peak,width_us=width,offset_us=(k-k0)/FS*1e6,
                               width_censored=censored,min_v=y.min()+base,max_v=y.max()+base))
                f = spectrum_frequency(c[k-120000:k-20000])
                if not np.isfinite(f) or i==12:
                    continue
                for label,point in [("event",k),("pseudo-1",k-20000),("pseudo-2",k-40000)]:
                    for gap_ms in (.5,1.5):
                        idx = np.arange(round(gap_ms*FS/1000),round((gap_ms+5)*FS/1000))
                        a = c[point-idx[-1]:point-idx[0]+1]
                        b = c[point+idx[0]:point+idx[-1]+1]
                        if max(np.max(abs(np.diff(a))),np.max(abs(np.diff(b))))>.2:
                            continue
                        fa,pa = cycle_fit(a,-idx[::-1]/FS,f)
                        fb,pb = cycle_fit(b,idx/FS,f)
                        ph.append(dict(file=file,ch=i,kind=label,gap_ms=gap_ms,
                                       phase_cycles=(pb-pa+.5)%1-.5,df_hz=fb-fa))
    df = pd.DataFrame(ev)
    waves = np.asarray(trace)
    for j,r in df.iterrows():
        others = df.file.ne(r.file)
        same = others & df.ch.eq(r.ch)
        for key, mask in [("own",same),("pooled",others)]:
            if mask.any():
                template = np.median(waves[mask],axis=0)
                idx = (ix >= 0)&(ix <= 24)
                df.loc[j,key+"_rmse_frac"] = np.sqrt(np.mean((waves[j,idx]-template[idx])**2))
    for j,r in df.iterrows():
        same = df.file.eq(r.file)&df.ch.ne(r.ch)
        if same.any():
            idx = (ix >= 0)&(ix <= 24)
            template = np.median(waves[same],axis=0)
            df.loc[j,"same_event_other_channels_rmse_frac"] = np.sqrt(np.mean((waves[j,idx]-template[idx])**2))
    return df,pd.DataFrame(ph),ix,waves


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    m = pd.DataFrame(sea())
    e,p,ix,waves = tank()
    for name,df in [("ladder",m),("tank_recovery",e),("tank_phase",p)]:
        df.to_csv(OUT/(name+".csv"),index=False,encoding="utf-8-sig")
    s = m.groupby(["ch","state","threshold","file"])[[f"M{i}" for i in range(5)]+["test_retained"]].median()
    q = s.groupby(level=[0,1,2]).median()
    q.to_csv(OUT/"ladder_summary.csv",encoding="utf-8-sig")
    fig,axs=plt.subplots(1,3,figsize=(13.5,4),layout="constrained")
    for (c,state,thr),r in q.iterrows():
        if state in {"pre","mid"} and thr!=.5:
            axs[0].plot(range(5),r.iloc[:5],marker="o",label=f"{c} {state} {thr:g}")
    axs[0].set(xticks=range(5),xticklabels=[f"M{i}" for i in range(5)],ylabel="Held-out score",
               title="Cycle model ladder")
    axs[0].legend(fontsize=7)
    for ch,g in e.groupby("ch"):
        axs[1].plot(ix/FS*1e6,np.median(waves[g.index],axis=0),label=ch,alpha=.75)
    axs[1].set(xlim=(-10,70),xlabel="Time from largest step (us)",ylabel="Voltage / signed peak",
               title="Tank: median normalized trace per channel")
    axs[1].legend(fontsize=7,ncol=3)
    for n,g in p.groupby("kind"):
        a=np.sort(abs(g.phase_cycles.to_numpy())*360)
        axs[2].step(a,np.arange(1,len(a)+1)/len(a),label=n)
    axs[2].set(xlabel="Absolute phase difference (deg)",ylabel="Cumulative fraction",
               title="Tank: event versus same-file controls")
    axs[2].legend(fontsize=8)
    fig.savefig(OUT/"comparison.png",dpi=155)
    print(q.round(3).to_string())
    print(e.groupby("ch")[["peak_v","width_us","own_rmse_frac","pooled_rmse_frac",
                          "same_event_other_channels_rmse_frac"]].median().round(4).to_string())
    p["abs_deg"]=abs(p.phase_cycles)*360
    print(p.groupby(["kind","gap_ms"]).abs_deg.agg(["count","median","max"]).round(2))


if __name__=="__main__":
    main()
