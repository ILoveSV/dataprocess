"""Look for the strong-end free frequency at weak battery switching edges."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.ndimage import uniform_filter1d

from fit_narrowline_envelope import FS, ROOT, OUT, channels, indexed, segment, line_projection

FREQ=(42500,42560,42625)
TAU=(.01,.04,.16)


def tone(t,f):
    z=2*np.pi*f*t
    return np.column_stack((np.cos(z),np.sin(z)))


def operator(t,carrier,keep):
    active=t>=0
    forced=tone(t,carrier)
    # Separate gains on the two sides, so a change of the drive is not treated as free response.
    base=np.column_stack((np.ones(len(t)),active,forced*active[:,None],forced*(~active[:,None])))
    w=np.hanning(len(t))*keep
    Q,_=np.linalg.qr(base*np.sqrt(w[:,None]),mode="reduced")
    K=[]
    for f in FREQ:
        quiet=tone(t,f)
        for tau in TAU:
            z=quiet*(active*np.exp(-np.maximum(t,0)/tau))[:,None]
            v=np.column_stack((quiet,z))*np.sqrt(w[:,None])
            v-=Q@(Q.T@v)
            # Score the two transient quadratures, allowing for a persistent line at that frequency.
            K.append(np.linalg.pinv(v)[-2:]*np.sqrt(w))
    return np.asarray(K)


def screen(y,t,carrier,on,random):
    # Exclude 2.5 ms on either side of the CH8 edge to limit timing error and switching spill.
    keep=abs(t)>=.0025
    # Use the same sample mask in the projection and in signal injection.
    act=t>=0
    B=np.column_stack((np.ones(len(t)),act,tone(t,carrier)*act[:,None],
                       tone(t,carrier)*(~act[:,None])))
    coef=np.linalg.lstsq(B[keep],y[keep],rcond=None)[0]
    h=B@coef
    v=(y-h)*keep
    K=operator(t,carrier,keep)
    z=K@v
    fixed=4
    amp=np.linalg.norm(z,axis=1)
    inj={}
    for a in (2,5,10,15,20,25,30,40):
        vals=[]
        for _ in range(8):
            phase=random.uniform(0,2*np.pi)
            u=(t>=0)*np.exp(-np.maximum(t,0)/.04)*np.cos(2*np.pi*42560*t+phase)
            vals.append(np.linalg.norm(K[fixed]@(v+u*keep*a*1e-6))*1e6)
        inj[a]=vals
    return amp*1e6, np.linalg.norm(coef[2:4] if on else coef[4:6])*1e6, inj


def main():
    paths=indexed()
    edges=pd.read_csv(ROOT/"analysis/battery_20261120/ch8_edges.csv")
    fs=FS
    rng=np.random.default_rng(42560)
    t=np.arange(-round(.08*fs),round(.08*fs))/fs
    rows, injected=[],[]
    view={}
    ft=np.arange(41900,42901,25)
    tt=np.arange(-.048,.061,.004)
    mt=np.arange(-2400,2400)/fs
    target=np.exp(-2j*np.pi*ft[:,None]*mt)*np.hanning(len(mt))
    target*=2/np.hanning(len(mt)).sum()*1e6
    mids=np.rint((tt+.08)*fs).astype(int)
    for tag,g in edges.groupby("tag"):
        if len(paths.get(tag,[]))!=1:
            continue
        with channels(paths[tag][0]) as ch:
            c,ref=ch[5],ch[7]
            for r in g.itertuples():
                s=r.time_s
                on=r.delta_mv<0
                if s<2 or (s+2)*fs>len(c):
                    continue
                z=segment(ref,s-.25,s+.25)
                smooth=uniform_filter1d(z,round(.020*fs))
                before,after=np.median(smooth[:40000]),np.median(smooth[-40000:])
                if abs(after-before)<.0015 or (after<before)!=on:
                    continue
                cand=np.arange(round(.10*fs),round(.40*fs))
                i=cand[np.argmin(abs(smooth[cand]-(before+after)/2))]
                edge=s-.25+i/fs
                a,b=(s+.65,s+1.85) if on else (s-1.85,s-.65)
                high=segment(c,a,b)
                carrier,_,_=line_projection(high,np.ones(len(high),dtype=bool))
                for k,q in [("edge",edge),("control1",edge-.31),("control2",edge+.31)]:
                    y=segment(c,q-.08,q+.08)
                    if len(y)!=len(t):
                        continue
                    amp,forced,inj=screen(y-y.mean(),t,carrier,on,rng)
                    cuts=y[mids[:,None]+np.arange(-2400,2400)]
                    view.setdefault(("on" if on else "off",k),[]).append(
                        abs((cuts-cuts.mean(axis=1,keepdims=True))@target.T)**2)
                    rows.append(dict(file=tag,edge=s,shift_ms=1000*(edge-s),direction="on" if on else "off",
                                     kind=k,forced_uv=forced,free_uv=amp[4],scan_max_uv=amp.max(),
                                     **{f"cand{i}_uv":v for i,v in enumerate(amp)}))
                    if k!="edge":
                        for depth,u in inj.items():
                            injected.extend(dict(file=tag,edge=s,kind=k,injected_uv=depth,recovered_uv=z) for z in u)
    d=pd.DataFrame(rows)
    b=pd.DataFrame(injected)
    for key,q in d.groupby("file"):
        ctrl=d[d.kind.ne("edge")&d.file.ne(key)]
        d.loc[q.index,"held_cutoff_uv"]=ctrl.free_uv.quantile(.95)
        d.loc[q.index,"held_scan_cutoff_uv"]=ctrl.scan_max_uv.quantile(.95)
        d.loc[q.index,"held_exceeds"]=(q.free_uv>ctrl.free_uv.quantile(.95)).to_numpy()
        d.loc[q.index,"held_scan_exceeds"]=(q.scan_max_uv>ctrl.scan_max_uv.quantile(.95)).to_numpy()
        b.loc[b.file.eq(key),"held_cutoff_uv"]=ctrl.free_uv.quantile(.95)
    d.to_csv(OUT/"weak_free_edge_scores.csv",index=False,encoding="utf-8-sig")
    b.to_csv(OUT/"weak_free_injection_scores.csv",index=False,encoding="utf-8-sig")
    print(d.groupby(["kind","direction"])[["free_uv","forced_uv","held_exceeds","held_scan_exceeds","shift_ms"]].agg(["size","median","sum"]).round(2).to_string())
    print("injection",b.assign(detect=b.recovered_uv>b.held_cutoff_uv).groupby("injected_uv").detect.mean())
    print("cutoff",d.held_cutoff_uv.min(),d.held_cutoff_uv.max())
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(1,2,figsize=(10.9,4.05),layout="constrained")
    g=d.groupby(["kind","direction"]).free_uv
    ax[0].boxplot([g.get_group((k,j)) for j in ("on","off") for k in ("control1","edge","control2")],
                  tick_labels=["前对照","开边沿","后对照","前对照","关边沿","后对照"],showfliers=False)
    ax[0].axhline(d.held_cutoff_uv.median(),color=".55",ls=":",lw=1)
    ax[0].set(title="42.56 kHz · 40 ms 衰减模板",ylabel="候选初始峰值 (µV)")
    hit=b.assign(detect=b.recovered_uv>b.held_cutoff_uv).groupby("injected_uv").detect.mean()
    ax[1].plot(hit.index,hit*100,"o-",color="#237c66")
    ax[1].set(xlabel="注入初始峰值 (µV)",ylabel="越过留出背景门槛 (%)",title="真实背景数字注入 · 42.56 kHz")
    for a in ax:
        a.grid(alpha=.15)
    fig.savefig(OUT/"weak_free_oscillation_check.png",dpi=160)
    fig,ax=plt.subplots(1,2,figsize=(10.9,3.85),layout="constrained",sharey=True)
    for a,j in zip(ax,("on","off")):
        ev=np.median(view[j,"edge"],axis=0)
        ref=np.median(np.concatenate([view[j,"control1"],view[j,"control2"]]),axis=0)
        # Off/on has a real forced-tone step; this display is not the two-tone detection statistic.
        band=10*np.log10(np.maximum(ev,1e-12)/np.maximum(ref,1e-12))
        im=a.pcolormesh(1000*tt,ft/1000,band.T,vmin=-10,vmax=10,cmap="RdBu_r",shading="auto")
        a.axhline(42.23,color=".18",ls=":",lw=.8)
        a.axhline(42.56,color=".18",ls="--",lw=.8)
        a.axvline(0,color=".18",lw=.8)
        a.set(title="开边沿" if j=="on" else "关边沿",xlabel="距 CH8 参考边沿 (ms)")
    ax[0].set_ylabel("频率 (kHz)")
    fig.colorbar(im,ax=ax,label="相对无边沿对照的局部功率 (dB)")
    fig.savefig(OUT/"weak_free_edge_time_frequency.png",dpi=160)


if __name__=="__main__":
    main()
