"""Digital injection on held-out historical blank currents, not sensor sensitivity."""
import numpy as np
import pandas as pd

from smu_feature_study import OUT
from smu_local_projection import project_windows, scores
from shape_plots import plt


def run():
    inv=pd.read_csv(OUT/"inventory_qc.csv")
    features=pd.read_csv(OUT/"local_projection_features.csv")
    calibrate=features[features.is_blank & features.repeat.le(3)&features.end_s.eq(10)]
    threshold=float(calibrate.local_offset_negative_z.max())
    rows=[]
    for r in inv[inv.is_blank & inv.repeat.gt(3)].itertuples():
        with np.load(OUT/"traces"/(r.tag+".npz")) as z: t,x=z["t"],z["current_na"]
        for kind in ("gaussian_sigma50ms","plateau500ms"):
            for center in (2.5,4.5,6.5):
                shape=(-np.exp(-.5*((t-center)/.05)**2) if kind.startswith("gaussian")
                       else -((t>=center)&(t<center+.5)).astype(float))
                for a in (0,.01,.02,.05,.1,.2,.5,1,2):
                    bt,loc,amp,noise,n=project_windows(t,x+a*shape)
                    out=scores(bt,loc,amp,noise,10.)
                    rows.append(dict(tag=r.tag,kind=kind,center_s=center,amplitude_na=a,
                        threshold=threshold,score=out["local_offset_negative_z"],
                        detected=out["local_offset_negative_z"]>threshold))
    trials=pd.DataFrame(rows)
    rates=trials.groupby(["kind","amplitude_na"]).agg(n=("tag","size"),
        backgrounds=("tag","nunique"),hits=("detected","sum"),hit_fraction=("detected","mean")).reset_index()
    trials.to_csv(OUT/"injection_trials.csv",index=False,encoding="utf-8-sig")
    rates.to_csv(OUT/"injection_rates.csv",index=False,encoding="utf-8-sig")
    fig,ax=plt.subplots(figsize=(7,4),layout="constrained")
    for kind,g in rates.groupby("kind"):
        ax.plot(g.amplitude_na,g.hit_fraction,"o-",label=kind)
    ax.set(xscale="symlog",xlabel="数字注入峰值 / nA",ylabel="本批回放命中比例",ylim=(-.03,1.03))
    ax.legend(); ax.set_title("8份留出空桶，各3个起点；12份另行定阈值；非物理灵敏度")
    fig.savefig(OUT/"injection_curves.png",dpi=150); plt.close(fig)
    print(rates.to_string(index=False))


if __name__=="__main__": run()
