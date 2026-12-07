"""Validate recovery laws and characterize remaining output-model errors."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from resolve_response_dynamics import OUT, tank, channels, FS, ROOT, cycle_fit, spectrum_frequency


DEST = ROOT/"analysis/output_model_validation_20261201"


def recover():
    events,_,ix,w = tank()
    t = ix[ix>=0]/FS*1e6
    waves = w[:,ix>=0]
    models = {
        "ramp": (lambda p: np.maximum(1-t/p[0],0), [28], [2.5], [500]),
        "exp": (lambda p: np.exp(-t/p[0]), [20], [.5], [500]),
        "biexp": (lambda p: p[0]*np.exp(-t/p[1])+(1-p[0])*np.exp(-t/p[2]),
                  [.6,12,70], [0,.5,.5], [1,500,500]),
        "ramp_tail": (lambda p: (1-p[0])*np.maximum(1-t/p[1],0)+p[0]*np.exp(-t/p[2]),
                      [.2,28,70], [0,2.5,.5], [1,500,500]),
    }
    result = []
    example = {}
    for j,r in events.iterrows():
        a = waves[events.ch.eq(r.ch)&events.file.ne(r.file)]
        y = waves[j]
        # Scale each event by the onset sample, not by the later trajectory.
        a = a/a[:,:1]
        y = y/y[0]
        row = r.to_dict()
        for name,(fn,x0,lo,hi) in models.items():
            p = least_squares(lambda p: (a-fn(p)).ravel(),x0,bounds=(lo,hi)).x
            pred = fn(p)
            for label,k in [("early",t<=60),("full", t<=200)]:
                row[name+"_"+label] = np.sqrt(np.mean((y[k]-pred[k])**2))
            if r.ch in (2,7,9) and r.ch not in example:
                example.setdefault(r.ch,{})[name] = pred
            elif r.ch in example and "raw" not in example[r.ch]:
                example[r.ch][name] = pred
        if r.ch in example and "raw" not in example[r.ch]:
            example[r.ch]["raw"] = y
        before = w[j,(ix<0)]*r.peak_v
        after = w[j,(ix>=24)&(ix<=80)]*r.peak_v
        row.update(after_sd_mv=after.std()*1e3,before_sd_mv=before.std()*1e3,
                   after_exact_zero=int(np.count_nonzero(after==0)))
        result.append(row)
    return pd.DataFrame(result),t,example,ix,w,events


def phases(events):
    rows = []
    d = pd.read_csv(ROOT/"experiments/202611_tank_e/array_events.csv").drop_duplicates("filename")
    for file,g in events.groupby("file"):
        path = "D:/Lab/raw/透明器件/"+d.loc[d.filename.eq(file),"path"].iloc[0]
        original = pd.read_csv(ROOT/"experiments/202611_tank_e/array_events.csv")
        e = original[original.filename.eq(file)].sort_values("score").iloc[-1]
        k = round((e.t_s+g.offset_us.median()*1e-6)*FS)
        with channels(path) as ch:
            for n in (1,2,3,4,5,6,11):
                c = ch[n-1]
                f = spectrum_frequency(c[k-120000:k-20000])
                if not np.isfinite(f):
                    continue
                for kind,s in [("event",k),("control",k-20000)]:
                    j = np.arange(-4400,-800)
                    f0,p0 = cycle_fit(c[s+j[0]:s+j[-1]+1],j/FS,f)
                    for ms in (-15,-10,-5,1.5,3,5,8,12,16,20):
                        a=round((ms-1)*FS/1000)
                        b=round((ms+1)*FS/1000)
                        t=np.arange(a,b)/FS
                        x=c[s+a:s+b]
                        if np.max(abs(np.diff(x)))>.2:
                            continue
                        z=np.sum((x-x.mean())*np.hanning(len(x))*np.exp(-2j*np.pi*f0*t))
                        p=(np.angle(z)/(2*np.pi)-p0+.5)%1-.5
                        rows.append(dict(file=file,ch=n,kind=kind,ms=ms,f0_hz=f0,
                                         phase_deg=p*360,time_us=p/f0*1e6))
    out = pd.DataFrame(rows)
    for _,g in out.groupby(["file","kind","ms"]):
        for i,row in g.iterrows():
            others=g[g.ch.ne(row.ch)]
            if len(others):
                out.loc[i,"other_channels_us"]=others.time_us.median()
                out.loc[i,"remaining_us"]=row.time_us-others.time_us.median()
    return out


def sea_residual():
    d = pd.read_csv(OUT/"ladder.csv")
    for i in range(5):
        d[f"M{i}_residual_mv"] = d.test_rms_mv*np.sqrt(1-d[f"M{i}"])
    return d


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    r,t,ex,ix,w,e=recover()
    p=phases(e)
    s=sea_residual()
    for name,data in [("recovery_models",r),("phase_evolution",p),("sea_residual",s)]:
        data.to_csv(DEST/(name+".csv"),index=False,encoding="utf-8-sig")
    cols=[c for c in r if c.endswith("early") or c.endswith("full")]
    print(r.groupby("ch")[cols+["after_sd_mv","after_exact_zero"]].median().round(4))
    print(s.groupby(["ch","state","threshold"])[["test_rms_mv","M3_residual_mv","M4_residual_mv"]].median().round(3))
    pp=p.copy()
    pp["absolute_us"]=abs(pp.time_us)
    pp["absolute_remaining_us"]=abs(pp.remaining_us)
    print(pp.groupby(["kind","ms"])[["time_us","absolute_us","absolute_remaining_us"]].median().round(3))
    fig,ax=plt.subplots(1,3,figsize=(14,4),layout="constrained")
    for name,y in ex[2].items():
        ax[0].plot(t,y,label=name,marker="." if name=="raw" else None)
    ax[0].set(xlim=(0,65), xlabel="us after peak",ylabel="Relative voltage",
              title="Tank CH2: left-out event and model predictions")
    ax[0].legend(fontsize=8)
    for j in e.index[e.ch.eq(2)]:
        ax[1].plot(ix/FS*1e6,w[j]*e.loc[j,"peak_v"]*1e3,alpha=.5)
    ax[1].set(xlim=(35,180),ylim=(-25,25),xlabel="us after jump",ylabel="V - reference (mV)",
              title="Tank CH2: raw detail after recovery")
    for kind,g in p.groupby("kind"):
        by=g.groupby(["file","ms"]).time_us.median().unstack(0)
        ax[2].plot(by.index,by.median(axis=1),marker="o",label=kind)
    ax[2].axvline(0,color=".5",lw=.8)
    ax[2].set(xlabel="Time relative to event (ms)",ylabel="Equivalent timing residual (us)",
              title="Tank: common timing residual by record")
    ax[2].legend()
    fig.savefig(DEST/"validation.png",dpi=155)


if __name__=="__main__":
    main()
