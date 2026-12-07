"""Re-test the confirmed 5 s on/5 s off protocol without treating any prefix as a blank."""
from itertools import product

import numpy as np

from seawater_20261126_analyze import (
    COLORS, FEATURES, load_all, read_smu, save, plt,
)
from seawater_20261126_extract import OUT

PERIODS = np.r_[10., np.arange(9.6,10.41,.1)]
PERIODS = np.unique(np.round(PERIODS,3))
PHYS = {"mean_uV":"µV", "wide_dB":"dB", "edge_dB":"dB",
        "bands_dB":"dB", "spectrum_dB":"dB", "current_pA":"pA", "near50_amp_pA":"pA"}


def cycle_coefficients(t,y,period,cut,degree=1):
    """Fit each complete cycle to a baseline, slope, and two harmonics."""
    blocks,starts=[],[]
    duration = t[-1]+.5*np.median(np.diff(t))
    before=cut-np.arange(1,int(np.floor(cut/period))+1)[::-1]*period
    after=cut+np.arange(int(np.floor((duration-cut)/period+1e-9)))*period
    for a in np.r_[before,after]:
        lo,hi=np.searchsorted(t,[a,a+period])
        if hi-lo<8:
            continue
        x=(t[lo:hi]-a)/period
        theta=2*np.pi*x
        design=np.column_stack([*[(x-.5)**d for d in range(degree+1)],np.cos(theta),np.sin(theta),
                                np.cos(2*theta),np.sin(2*theta)])
        if np.linalg.matrix_rank(design)<design.shape[1]:
            continue
        beta=np.linalg.pinv(design)@y[lo:hi]
        blocks.append(beta[[-4,-2]]+1j*beta[[-3,-1]])
        starts.append(a)
    return np.asarray(starts),np.stack(blocks) if blocks else np.empty((0,2,y.shape[1]))


def holdout(coef,starts,period,cut):
    train=coef[starts+period<=cut+1e-9]
    check=coef[starts>=cut-1e-9]
    if len(train)<2 or len(check)<2:
        return None
    z=train.mean(axis=0)
    spread=np.sqrt(np.mean(abs(train-z)**2,axis=0))
    strength=abs(z)/np.maximum(spread,1e-12)
    phase=z/np.maximum(abs(z),1e-12)
    project=(check*phase.conj()).real
    return z,strength,project


def sign_p(values):
    x=np.asarray(values)
    signs=np.array(list(product((-1,1),repeat=len(x))),dtype=float)
    return float(np.mean((signs@x)>=x.sum()-1e-10))


def assess(label,family,t,y,names):
    assert len(t)==len(y) and np.isfinite(y).all()
    duration=t[-1]+.5*np.median(np.diff(t))
    fits={}
    for p in PERIODS:
        start,coef=cycle_coefficients(t,y,float(p),duration/2)
        ans=holdout(coef,start,p,duration/2)
        if ans is not None:
            fits[p]=ans
    rows=[]
    for h in (0,1):
        if not fits:
            continue
        strongest=max(fits,key=lambda p:np.max(fits[p][1][h]))
        if family in {"mean_uV","wide_dB","bands_dB","current_pA","near50_amp_pA"}:
            anchors=[j for j,n in enumerate(names) if n in ("CH8","CH6:42k","CH8:4k","current","near50_amp")]
        else:
            anchors=[]
        for mode,p in [('fixed10',10.),('jittered',strongest)]:
            if p not in fits:
                continue
            z,s,project=fits[p]
            lead=int(s[h].argmax())
            for j in ([lead]+[i for i in anchors if i!=lead] if mode=="fixed10" else [lead]):
                v=project[:,h,j]
                rows.append(dict(file=label,family=family,mode=mode,period=float(p),
                                 harmonic=h+1,feature=names[j],top_train=bool(j==lead),
                                 train=float(abs(z[h,j])),train_strength=float(s[h,j]),
                                 phase_s=float(np.angle(z[h,j])/(2*np.pi)*p/(h+1)%(p/(h+1))),
                                 test=float(v.mean()),signs=int((v>0).sum()),n=len(v),
                                 held_p=sign_p(v),test_cycles=v.tolist()))
    return rows


def tdms_features(q):
    tr=q["tr"]; spec=q["spec"]; good=~q["bad"]
    ch=[f"CH{i}" for i in (np.flatnonzero(good)+1)]
    x=tr[:,good]; p=spec[:,good]
    t=(np.arange(len(x))+.5)*.1
    ts=np.arange(len(p))+.5
    floor=lambda a:np.maximum(a,1e-30)
    yield "mean_uV",t,x[:,:,0]*1e6,ch
    yield "wide_dB",t,20*np.log10(floor(x[:,:,1])),ch
    yield "edge_dB",t,20*np.log10(floor(x[:,:,4])),ch
    yield "bands_dB",t,10*np.log10(floor(x[:,:,5:])).reshape(len(x),-1),[f"{c}:{m}" for c in ch for m in FEATURES[5:]]
    keep=q["centers"]<200000
    p=p[:,:,keep]
    yield "spectrum_dB",ts,10*np.log10(floor(p)).reshape(len(p),-1),[f"{c}:{int(f)}Hz" for c in ch for f in q["centers"][keep]]


def smu_features(row,t,y):
    if "fitted50_hz" not in row:
        yield "current_pA",t,y[:,None],["current"]
        return
    result=[]; tt=[]
    for a in np.arange(0,np.floor(t[-1])):
        match=(t>=a)&(t<a+1)
        w=t[match]*2*np.pi*50
        if len(w)<25:
            continue
        beta=np.linalg.lstsq(np.column_stack([np.ones(len(w)),np.cos(w),np.sin(w)]),y[match],rcond=None)[0]
        tt.append(a+.5);result.append([beta[0],np.hypot(*beta[1:])])
    result=np.asarray(result); tt=np.asarray(tt)
    yield "current_pA",tt,result[:,0:1],["current"]
    yield "near50_amp_pA",tt,result[:,1:2],["near50_amp"]


def trend_sensitivity(t,y,label,feature):
    duration=t[-1]+.5*np.median(np.diff(t))
    rows=[]
    for degree in (1,2,3):
        ts,coef=cycle_coefficients(t,y[:,None],10.,duration/2,degree)
        ans=holdout(coef,ts,10.,duration/2)
        if ans is None:
            continue
        z,_,test=ans
        v=test[:,0,0]
        rows.append(dict(file=label,feature=feature,degree=degree,train=float(abs(z[0,0])),
                         test=float(v.mean()),signs=int((v>0).sum()),n=len(v),held_p=sign_p(v)))
    return rows


def summary_plot(rows):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    plots=[("current_pA","源表电流（pA）",1), ("near50_amp_pA","源表约 50 Hz 幅值（pA）",1),
           ("mean_uV","TC2 CH8 电平（µV）",1), ("bands_dB","TC2 CH6 约 42 kHz（dB）",1)]
    fig,axes=plt.subplots(2,2,figsize=(12.5,7),layout="constrained")
    for ax,(family,title,h) in zip(axes.flat,plots):
        xs=[r for r in rows if r["mode"]=="fixed10" and r["harmonic"]==h and r["family"]==family]
        xs=[r for r in xs if r["file"].startswith("SMU") or
            (r["file"].startswith("TC2") and r["feature"]==("CH8" if family=="mean_uV" else "CH6:42k"))]
        for i,r in enumerate(xs):
            x=np.asarray(r["test_cycles"])
            ax.scatter(i+np.linspace(-.12,.12,len(x)),x,s=23,color=COLORS[0],alpha=.78)
            ax.scatter(i,r["train"],s=45,marker="^",color=COLORS[1],zorder=3)
            ax.scatter(i,r["test"],s=56,marker="_",color="black",zorder=3)
        ax.axhline(0,color=".4",ls="--",lw=.8)
        ax.set_title(title,loc="left",fontsize=11)
        ax.set_xticks(range(len(xs)),[r["file"].replace("SMU ","").replace("TC2 ","") for r in xs],rotation=10)
        ax.grid(axis="y",alpha=.18)
    fig.suptitle("5 秒通 / 5 秒断复核：10 秒周期的幅值、相位能否在后半段复现？\n"
                 "橙三角：前半段拟合幅值；蓝点：后半段每周期在该相位上的有符号幅值；黑横线：后半段均值。",
                 fontsize=14,fontweight="bold")
    fig.savefig(OUT/"confirmed_5s_cycle_audit.png",dpi=152)
    plt.close(fig)


def main():
    rows=[]; files=[]; sensitivity=[]
    for q in load_all():
        m=q["meta"]
        if m["blank"]:
            continue
        label=f"{m['device']} {m['distance']}m β{m['angle']}"
        files.append((label,m["tag"],m["duration"]))
        for f,t,y,n in tdms_features(q):
            rows.extend(assess(label,f,t,y,n))
            if m["device"]=="TC2" and f=="mean_uV" and "CH8" in n:
                sensitivity.extend(trend_sensitivity(t,y[:,n.index("CH8")],label,"CH8 mean (uV)"))
        print("TDMS",label,flush=True)
    for r,t,y in read_smu():
        label=f"SMU {r['distance']}m {r['name'].removesuffix('.csv')}"
        files.append((label,r["name"],r["duration_s"]))
        for f,ts,v,n in smu_features(r,t,y):
            rows.extend(assess(label,f,ts,v,n))
            if r["distance"]==.1:
                sensitivity.extend(trend_sensitivity(ts,v[:,0],label,"current (pA)"))
    save("confirmed_5s_cycle_trials.json",rows)
    save("confirmed_5s_cycle_records.json",files)
    save("confirmed_5s_trend_sensitivity.json",sensitivity)
    summary_plot(rows)
    for label,_,_ in files:
        selected=[r for r in rows if r["file"]==label and r["top_train"]]
        low=sorted(selected,key=lambda r:r["held_p"])[:3]
        print(label,[(r["family"],r["feature"],r["mode"],r["harmonic"],r["period"],round(r["train"],3),
                       round(r["test"],3),r["signs"],r["n"],r["held_p"]) for r in low],flush=True)


if __name__=="__main__":
    main()
