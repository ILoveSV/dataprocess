"""Audit supplemental SMU features on matched short-record time intervals."""

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import lombscargle

from shape_plots import plt
from smu_feature_study import read_record


DEST = Path(__file__).resolve().parents[1]/"analysis/smu_battery_20261124_recheck"
F = np.arange(1,35.001,.1)
DURATION = 1.2


def spectrum(t,x):
    u = t-t[0]
    design = np.column_stack((np.ones(len(u)),u-u.mean(),np.sin(100*np.pi*u),np.cos(100*np.pi*u)))
    y = x-design@np.linalg.lstsq(design,x,rcond=None)[0]
    return lombscargle(u,y,2*np.pi*F,normalize=True,floating_mean=True)


def main():
    files = pd.read_csv(DEST/"files.csv")
    windows = pd.read_csv(DEST/"windows.csv")
    events = pd.read_csv(DEST/"events.csv")
    rows, spectra = [], []
    for rec in files[files.duration_s<30].itertuples():
        path = Path(rec.file)
        on,off = events[events.file==rec.file].time_s.to_numpy()
        w = windows[windows.file==rec.file]
        t = w.time_center_s
        pre = (t>=.2)&(t<on-.3)
        mid = (t>=on+.3)&(t<off-.3)
        row = dict(group=rec.group,file=path.name,on_s=on,off_s=off,
                   amp50_before_na=w.fit50_peak_na[pre].median(),amp50_inside_na=w.fit50_peak_na[mid].median(),
                   residual_before_na=w.residual_rms_na[pre].median(),residual_inside_na=w.residual_rms_na[mid].median())
        stop = on-.35
        center = (on+off)/2
        if stop-DURATION>=.35 and off-on>=DURATION+.7:
            tr,x,v,_ = read_record(path)
            mask=[(tr>=stop-DURATION)&(tr<stop),(tr>=center-DURATION/2)&(tr<center+DURATION/2)]
            p = np.stack([spectrum(tr[m],x[m]) for m in mask])
            spectra.append(p)
            row.update(active_peak_hz=F[p[1].argmax()],active_peak_ls=p[1].max(),
                       voltage_median_delta_uv=1e6*(np.median(v[mask[1]])-np.median(v[mask[0]])))
        rows.append(row)
    table = pd.DataFrame(rows)
    table.to_csv(DEST/"supplemental_features.csv",index=False,encoding="utf-8-sig")
    plot(table,np.stack(spectra))
    print(table.round(5).to_string(index=False))


def plot(table,spectra):
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":10,
                         "axes.spines.top":False,"axes.spines.right":False})
    fig,(amp,noise,ls) = plt.subplots(1,3,figsize=(14,4.75),layout="constrained",
                                       gridspec_kw={"width_ratios":[.85,.85,1.55]})
    for ax,n,title in [(amp,"amp50","约 50 Hz 拟合幅值"),(noise,"residual","扣除约 50 Hz 后的残差 RMS")]:
        for row in table.itertuples(index=False):
            color = "#187184" if row.group=="16.3V" else "#a35837"
            ax.plot([0,1],[getattr(row,f"{n}_before_na"),getattr(row,f"{n}_inside_na")],"o-",
                    color=color,alpha=.60,lw=.85,ms=3)
        ax.set(xticks=[0,1],xticklabels=["活动前","活动中"],xlim=(-.25,1.25),ylabel="电流（nA）",title=title)
        ax.grid(axis="y",alpha=.18)
    noise.set_yscale("log")
    for p in spectra[:,1,:]:
        ls.plot(F,p,color="#609199",alpha=.30,lw=.75)
    ls.plot(F,np.median(spectra[:,1,:],axis=0),color="#175d6c",label="活动段中位谱形",lw=1.7)
    ls.plot(F,np.median(spectra[:,0,:],axis=0),color="#726d62",label="活动前中位谱形",lw=1.25,ls="--")
    ls.set(title=f"残差谱形｜{len(spectra)} 条，各取等长 {DURATION:g} s",xlabel="频率（Hz）",ylabel="归一化 Lomb–Scargle 分数")
    ls.legend(frameon=False,fontsize=8)
    ls.grid(alpha=.18)
    fig.suptitle("11 月 24 日源表短记录｜新增波动并非约 50 Hz 幅值变大",fontsize=15)
    fig.supxlabel("左两图：每条线一份记录，蓝为 16.3 V，橙为 20.1 V。右图比较谱形，纵轴不是功率或 RMS。",fontsize=9)
    fig.savefig(DEST/"supplemental_feature_checks.png",dpi=170)
    plt.close(fig)


if __name__=="__main__":
    main()
