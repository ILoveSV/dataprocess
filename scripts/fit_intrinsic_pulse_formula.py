"""Test a damped ring and delayed double-exponential on held-out cycle templates."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from audit_intrinsic_waveform_fingerprint import center_frequency
from inspect_raw_excursions import FS, ROOT, channels, segment

OUT = ROOT/"analysis/intrinsic_pulse_formula_20261201"
N = 96
PHASE = (np.arange(N)+.5)/N


def template(ch, begin):
    traces, freqs = [], []
    for s in begin+np.arange(12)*.1:
        x = segment(ch,s,s+.1)
        x = x-x.mean()
        t = np.arange(len(x))/FS
        spec = abs(np.fft.rfft(x*np.hanning(len(x))))
        anchor = max(range(400,860), key=lambda k: spec[k])*10
        f = center_frequency(x,anchor)
        z = np.sum(x*np.hanning(len(x))*np.exp(-2j*np.pi*f*t))
        bins = (((t*f+np.angle(z)/(2*np.pi))%1)*N).astype(int)
        traces.append(np.bincount(bins,weights=x*1000,minlength=N)/np.bincount(bins,minlength=N))
        freqs.append(f)
    return np.mean(traces,axis=0),np.median(freqs),np.asarray(traces)


def parts(p):
    b, onset, c, s, decay, ring = p[:6]
    q = -decay+2j*np.pi*ring
    pos = np.real((c+1j*s)*np.exp(q*((PHASE-onset)%1))/(-np.expm1(q)))
    neg = np.zeros_like(pos)
    if len(p)>6:
        amp, delay, fast, extra = p[6:]
        v = (PHASE-onset-delay)%1
        slow = fast+extra
        neg = -amp*(np.exp(-v/slow)/(-np.expm1(-1/slow))-
                    np.exp(-v/fast)/(-np.expm1(-1/fast)))
    return b,pos,neg


def fit(y, full):
    normal = max(np.ptp(y),1)
    yp = y/normal
    # Search discrete onset neighborhoods because the causal onset is discontinuous.
    peaks = np.argsort(yp)[-7:]
    onsets = ((PHASE[peaks,None]-np.array([.008,.025,.05,.085]))%1).ravel()
    best = None
    for onset in np.unique(np.round(onsets,3)):
        upper = (np.floor(onset*N+.5)+.5)/N
        lower = upper-1/N
        for ring in (8.,12.,16.):
            x0 = [0,(upper+lower)/2,.5,.15,16,ring]
            lo = [-1,lower+1e-7,-2,-2,1,3]
            hi = [1,upper-1e-7,2,2,150,27]
            if full:
                for target,extra_fast in [(np.argmin(yp),.018)]:
                    delay = (PHASE[target]-onset-.015)%1
                    x0 += [.75,np.clip(delay,.026,.944),.009,extra_fast]
                lo += [0,.025,.002,.003]
                hi += [5,.945,.15,.25]
            r = least_squares(lambda p: sum(parts(p))-yp,x0,bounds=(lo,hi),
                              max_nfev=115)
            if best is None or r.cost<best.cost:
                best = r
    return best.x,normal


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    cases = [("海试 TC1 CH12","20261130161825",12,1.,10.6),
             ("海试 TC2 CH9","20261130160727",9,1.,10.6),
             ("电池 TC2 CH6","20261120152806",6,1.4,10.6),
             ("SJQ 背景 TC1 CH5","20261124194217",5,1.,6.)]
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(4,2,figsize=(11.2,9),layout="constrained")
    detail,bx=plt.subplots(1,2,figsize=(11,3.7),layout="constrained")
    rows=[]
    for i,(label,key,n,a,b) in enumerate(cases):
        path, = Path("D:/Lab/raw").rglob(key+"*.tdms")
        with channels(path) as ch:
            train,f,windows=template(ch[n-1],a)
            test,testf,_=template(ch[n-1],b)
        time=PHASE/testf*1e6
        p0,scale=fit(train,False)
        p,_=fit(train,True)
        base,ring,reverse=parts(p)
        pred=(base+ring+reverse)*scale
        simple=sum(parts(p0))*scale
        rmse=lambda y: float(np.sqrt(np.mean((y-test)**2)))
        score=1-rmse(pred)**2/np.var(test)
        rows.append(dict(case=label,f_train_hz=f,f_test_hz=testf,fit_start_s=a,test_start_s=b,
                         rmse_full_mv=rmse(pred),rmse_ring_mv=rmse(simple),rmse_empirical_mv=rmse(train),
                         r2_full=score,ring_hz=p[5]*f,delay_us=p[7]/f*1e6,
                         decay_us=1/(p[4]*f)*1e6,fast_us=p[8]/f*1e6,
                         slow_us=(p[8]+p[9])/f*1e6))
        ax[i,0].plot(time,test,"o",ms=2.7,color="#252525",label="留出实测周期")
        ax[i,0].plot(time,pred,"-",lw=1.5,color="#16745e",label="振铃＋反向峰")
        ax[i,0].plot(time,simple,"--",lw=1.1,color="#b06b40",label="只有振铃")
        ax[i,0].set_title(label,loc="left")
        ax[i,1].plot(time,test-pred,color="#16745e",label="完整公式残差")
        ax[i,1].plot(time,test-train,color="#7c7c7c",alpha=.8,label="实测模板残差")
        ax[i,1].axhline(0,color="0.65",lw=.6)
        ax[i,1].set_title(f"留出 R² = {score:.3f} · 完整公式 RMSE = {rmse(pred):.2f} mV",loc="left")
        for aa in ax[i]:
            aa.set_ylabel("电压 (mV)")
            aa.grid(alpha=.13)
        if i<2:
            bb=bx[i]
            for y,name,color in [(test,"留出实测","#252525"),(pred,"两项之和","#16745e"),
                                 (ring*scale,"阻尼振铃项","#3d6894"),
                                 (reverse*scale,"双指数反向峰项","#b06b40")]:
                bb.plot(time,y,label=name,color=color,lw=1.3)
            bb.set(xlabel="周期内时间 (µs)",ylabel="电压 (mV)",title=label)
            bb.legend(fontsize=8)
            bb.grid(alpha=.13)
    for aa in ax[0]:
        aa.legend(fontsize=8)
    for aa in ax[-1]:
        aa.set_xlabel("周期内时间 (µs)")
    fig.savefig(OUT/"held_out_waveform_fit.png",dpi=170)
    detail.savefig(OUT/"component_decomposition.png",dpi=170)
    df=pd.DataFrame(rows)
    df.to_csv(OUT/"scores.csv",index=False,encoding="utf-8-sig")
    print(df.round(3).to_string(index=False))


if __name__=="__main__":
    main()
