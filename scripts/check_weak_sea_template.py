"""Screen weak CH12 residuals for a fixed independently built strong-dip shape."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import fftconvolve, find_peaks

from scan_nonlinear_transition import OUT, FS, matched, channels, segment
from audit_intrinsic_waveform_fingerprint import center_frequency
from resolve_response_dynamics import spectrum_frequency


def residual(ch,a,b,f):
    x=segment(ch,a,b)
    x=x[:len(x)//40000*40000].reshape(-1,40000)
    t=np.arange(40000)/FS
    w=np.hanning(len(t))
    ys=[]
    for v in x:
        v=v-v.mean()
        fr=center_frequency(v,f)
        c=np.sum(v*w*np.exp(-2j*np.pi*fr*t))
        idx=(((fr*t+np.angle(c)/(2*np.pi))%1)*72).astype(int)
        template=np.bincount(idx,weights=v)/np.bincount(idx)
        ys.append(v-template[idx])
    return np.array(ys)


def scores(x,h):
    ss=[]
    for a in x:
        q=fftconvolve(a,h[::-1],mode="valid")
        ss.extend(q[find_peaks(q,distance=round(.0005*FS))[0]])
    return np.asarray(ss)


def main():
    strong=pd.read_csv(OUT/"sea_dip_recovery_fits.csv")
    h=[]
    for file,g in strong[strong.width_us.between(200,300)].groupby("file"):
        path,=Path("D:/Lab/raw").rglob(file+".tdms")
        with channels(path) as ch:
            for r in g.itertuples():
                k=round(r.t_s*FS)
                # Include the edge before the trough and the first 170 us of recovery.
                z=ch[11][k-12:k+68]
                h.append((z-np.mean(z[:5]))/r.depth_v)
    h=np.median(h,axis=0)
    h-=h.mean()
    h/=h@h
    rows=[]
    for series,v,p in matched():
        if "TC1" not in series:
            continue
        with channels(p) as ch:
            c=ch[11]
            f=spectrum_frequency(segment(c,1,1.3))
            if not np.isfinite(f):
                continue
            train=scores(residual(c,1,2,f),h)
            if len(train)<2:
                continue
            th=np.quantile(train,.999)
            reverse_th=np.quantile(scores(residual(c,1,2,f),h[::-1]),.999)
            for state,a,b in [("pre",2,2.8),("mid",5.5,7.7),("post",10.5,12.3)]:
                x=residual(c,a,b,f)
                s=scores(x,h)
                if len(s):
                    reverse=scores(x,h[::-1])
                    rows.append(dict(series=series,voltage=v,file=p.stem,state=state,
                                     match_rate_hz=sum(s>th)/(len(x)*.1),
                                     reversed_rate_hz=sum(reverse>reverse_th)/(len(x)*.1),
                                     q999_mv=np.quantile(s,.999)*1000,cutoff_mv=th*1000))
    out=pd.DataFrame(rows)
    out.to_csv(OUT/"nonlinear_weak_template.csv",index=False,encoding="utf-8-sig")
    print(out.groupby(["series","voltage","state"])[["match_rate_hz","reversed_rate_hz","q999_mv"]].median().round(3))


if __name__=="__main__":
    main()
