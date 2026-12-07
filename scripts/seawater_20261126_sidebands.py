"""Validate mirrored sideband families across full TC2 acquisitions and blanks."""
import numpy as np
from scipy.ndimage import uniform_filter1d

from seawater_20261126_analyze import COLORS, load_all, pair, save, plt
from seawater_20261126_line_audit import native_bins, refine
from seawater_20261126_extract import OUT

CASES = [(0,1,7,(5740,5830),(1550,2350),(420,800)),
         (0,2,6,(6770,6870),(1100,1670),(2600,3240)),
         (90,5,5,(8280,8380),(450,950),(500,1020))]
FREQ = np.arange(36800,45401)


def sidebands(meta, ch, order, base, limits):
    omega = np.arange(*base)
    p0,p = native_bins(meta,ch,omega,FREQ)
    arg=p0[:,1:-1].argmax(axis=1)+1
    f0=refine(p0,arg)+omega[0]
    h=order*f0
    smooth=uniform_filter1d(p,41,axis=1)
    df=FREQ[None,:]-h[:,None]
    s=[]
    for sign in (-1,1):
        region=(df*sign>=limits[0])&(df*sign<=limits[1])
        which=np.where(region,smooth,-1).argmax(axis=1)
        s.append((FREQ[which],np.sqrt(smooth[np.arange(len(h)),which]*41)*1e6))
    (lo,alo),(hi,ahi)=s
    return h,lo,hi,alo,ahi


def main():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    data=[q for q in load_all() if q["meta"]["device"]=="TC2"]
    fig,axes=plt.subplots(2,3,figsize=(14.2,6.1),sharex="col",layout="constrained")
    rows=[]
    for j,(angle,ch,order,base,limits,blank_limits) in enumerate(CASES):
        item,=[q for q in data if q["meta"]["angle"]==angle and not q["meta"]["blank"]]
        blank=pair(item,data)
        for q,range_,col,lab in [(item,limits,COLORS[0],"目标目录"),(blank,blank_limits,COLORS[1],"同角度空白")]:
            m=q["meta"]
            h,lo,hi,alo,ahi=sidebands(m,ch,order,base,range_)
            t=np.arange(len(h))+.5
            axes[0,j].plot(t,hi-h,color=col,label=lab)
            axes[0,j].plot(t,h-lo,color=col,ls="--",lw=1)
            axes[1,j].plot(t,ahi,color=col,label=lab)
            axes[1,j].plot(t,alo,color=col,ls="--",lw=1)
            err=abs((lo+hi)/2-h)
            row=dict(tag=m["tag"],angle=angle,ch=ch,blank=m["blank"],order=order,
                     searched_offset_hz=list(range_), upper_frequency_range_hz=[int(hi.min()),int(hi.max())],
                     upper_frequency_first_last_hz=[float(np.median(hi[:5])),float(np.median(hi[-5:]))],
                     upper_rms_uv=float(np.median(ahi)),lower_rms_uv=float(np.median(alo)),
                     symmetry_median_hz=float(np.median(err)),symmetry_p95_hz=float(np.quantile(err,.95)))
            rows.append(row); print(row,flush=True)
        axes[0,j].set_title(f"β{angle}  /  CH{ch}  /  第 {order} 谐波两侧")
        axes[1,j].set_xlabel("各文件相对时间（s）")
        for a in axes[:,j]:a.grid(alpha=.2);a.set_xlim(0,150)
    axes[0,0].legend(fontsize=9)
    axes[0,0].set_ylabel("距本通道谐波中心（Hz）")
    axes[1,0].set_ylabel("侧带 41 Hz 范围 RMS（µV）")
    fig.suptitle("TC2：42 kHz 附近多处漂移成分与本通道谐波成对分布\n"
                 "实线：上侧带；虚线：下侧带。目标与空白分别跟踪，两者不是同时采集。",
                 fontsize=14,fontweight="bold")
    fig.savefig(OUT/"tc2_mirrored_sidebands.png",dpi=150)
    save("tc2_mirrored_sidebands.json",rows)
    plt.close(fig)


if __name__=="__main__":
    main()
