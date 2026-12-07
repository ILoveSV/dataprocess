"""Visual and descriptive comparisons for the intrinsic spectral comb tracks."""
import json

import numpy as np
import pandas as pd

from battery_comb_tracking import DEST, DT, OUT, STACK
from battery_20261120_stack import plt, PRIMARY
from battery_20261120_test import sections

REGIONS=("background","down_plateau","up_plateau")
COLORS=("#777777","#176b90","#bb6036")
LABELS=("背景","下跳后平台","上跳后平台")


def timing(inv,edges,cycles):
    a=edges[(edges.tag==inv["tag"]) & edges.edge_used]
    b=cycles[(cycles.tag==inv["tag"]) & cycles.state.eq("bg")]
    specs=[]
    for state,lo,hi in sections(inv["group"],inv["duration_s"]):
        if state=="bg":
            specs.append((lo,hi,"background"))
        else:
            e=edges[(edges.tag==inv["tag"]) & (edges.time_s>=lo) & (edges.time_s<hi)]
            for x,y in zip(e.itertuples(),list(e.itertuples())[1:]):
                if x.polarity!=y.polarity and 4<=y.time_s-x.time_s<=6:
                    specs.append((x.time_s+1,y.time_s-1,"down_plateau" if x.polarity<0 else "up_plateau"))
    actual=[(r.time_s,r.polarity,"active") for r in a.itertuples()]
    pseudo=[(t,s,"background") for r in b.itertuples() for t,s in [(r.start_s,-1),(r.mid_s,1)]]
    bg_pairs=[(r.start_s+1,r.mid_s-1,r.mid_s+1,r.end_s-1) for r in b.itertuples()]
    return specs,actual+pseudo,bg_pairs


def powers(c):
    amp=np.maximum(abs(c),1e-30)
    return 20*np.log10(amp),20*np.log10(amp/amp[:,:1])


def step_fit(t,x,at):
    shift=t-at
    keep=(abs(shift)<=1.3)&(abs(shift)>=.3)
    v=shift[keep]
    if (v<0).sum()<3 or (v>0).sum()<3:
        return None
    design=np.column_stack((np.ones(len(v)),v,v>0))
    return np.linalg.lstsq(design,x[keep],rcond=None)[0][2]


def plots(ch,records,h,states):
    indices=list(range(len(h)))
    cols=plt.get_cmap("tab10")
    for freq in (True,False):
        fig,axes=plt.subplots(4,4,figsize=(17,9),layout="constrained")
        for ax,(record,t,f,c,intervals,events) in zip(axes.flat,records):
            if freq:
                # Plot deviations in the fundamental-equivalent frequency scale.
                y=f/h-f[0,0]
            else:
                y=abs(c)*1000
                ax.set_yscale("log")
            for i in indices:
                ax.plot(t,y[:,i],color=cols(i),lw=.68 if i else 1.1,label=f"H{h[i]}")
            for a,b,region in intervals:
                ax.axvspan(a,b,color=COLORS[REGIONS.index(region)],alpha=.09,lw=0)
            for at,sign,source in events:
                if source=="active":
                    ax.axvline(at,color=COLORS[1 if sign<0 else 2],lw=.55,alpha=.55)
            ax.set(title=f'{record["tag"]} · 起始 $f_1$={f[0,0]:.2f} Hz' if freq else record["tag"],
                   xlabel="文件内时间 (s)")
            ax.grid(alpha=.18)
        for ax in list(axes.flat)[len(records):]:
            ax.set_axis_off()
        fig.legend(*axes.flat[0].get_legend_handles_labels(),loc="outside lower center",ncol=len(h))
        fig.suptitle(f"CH{ch}｜"+("频率轨迹：$f_h/h$ 减去文件起始基频 (Hz)" if freq else "各谐波峰值幅度 (mV)"))
        fig.savefig(DEST/f"ch{ch:02d}_{'frequency' if freq else 'amplitude'}.png",dpi=125)
        plt.close(fig)
    phase=np.linspace(0,1,601)
    basis=np.exp(2j*np.pi*phase[:,None]*h)
    fig,axes=plt.subplots(2,2,figsize=(12,7),layout="constrained")
    for region,color,label in zip(REGIONS,COLORS,LABELS):
        rows=states[region]
        if not rows:
            continue
        shape=np.stack([z[0] for z in rows])
        normalized=shape/abs(shape[:,:1])
        for row in normalized:
            axes[0,1].plot(phase,(basis@row).real,color=color,lw=.45,alpha=.16)
        axes[0,0].plot(phase,(basis@shape.mean(0)).real*1000,color=color,label=label,lw=1.35)
        axes[0,1].plot(phase,(basis@normalized.mean(0)).real,color=color,label=label,lw=1.35)
        ratios=np.stack([z[1] for z in rows])
        detune=np.stack([z[2] for z in rows])
        d=np.arange(len(h))+(REGIONS.index(region)-1)*.17
        for ax,x in [(axes[1,0],ratios),(axes[1,1],detune)]:
            ax.errorbar(d,np.median(x,axis=0),yerr=[np.median(x,axis=0)-np.min(x,axis=0),
                        np.max(x,axis=0)-np.median(x,axis=0)],color=color,label=label,
                        fmt="o",ms=3,capsize=2,lw=.8)
    axes[0,0].set(title="相位重建（所选谐波）",ylabel="相干电压 (mV)",xlabel="相位 / 周期")
    axes[0,1].set(title="按基频幅值归一：细线为各文件",ylabel="相干电压 / $A_1$",xlabel="相位 / 周期")
    axes[1,0].set(title="各阶幅值比，文件中位和最小–最大",ylabel=r"$20\log_{10}(A_h/A_1)$ (dB)")
    axes[1,1].set(title="各阶偏离整数倍，文件中位和最小–最大",ylabel="$f_h - h f_1$ (Hz)")
    for ax in axes[1]:
        ax.set(xticks=np.arange(len(h)),xticklabels=[f"H{x}" for x in h])
    for ax in axes.flat:
        ax.grid(alpha=.2)
    axes[0,0].legend(fontsize=8)
    fig.suptitle(f"CH{ch}｜以自身基频相位为零点；三种状态")
    fig.savefig(DEST/f"ch{ch:02d}_phase_shape.png",dpi=140)
    plt.close(fig)


def report():
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    inventory=json.loads((OUT/"inventory.json").read_text("utf-8"))
    edges=pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    cycles=pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    out=[]; steps=[]; pairs=[]; shape_rows=[]
    for ch in PRIMARY+1:
        records=[];states={r:[] for r in REGIONS}; tracks=[]
        for r in inventory:
            tag=r["tag"]
            intervals,events,bg_pairs=timing(r,edges,cycles)
            with np.load(DEST/"tracks"/f"{tag}_ch{ch:02d}.npz") as z:
                t,f,c,h=(z[k] for k in ("t","f","c","h"))
            db,ratio=powers(c)
            detune=f-f[:,:1]*h
            x=np.stack((f,db,ratio,detune),axis=-1)
            markers=[(z.time_s,z.polarity,"active") for z in edges[edges.tag==tag].itertuples()]
            records.append((r,t,f,c,intervals,markers))
            region_features={}
            shapes={}
            labels=np.full(len(t),"other",dtype=object)
            for region in REGIONS:
                use=np.zeros(len(t),dtype=bool)
                for a,b,label in intervals:
                    if label==region:
                        use|=(t-DT/2>=a-1e-9)&(t+DT/2<=b+1e-9)
                if not use.any():
                    continue
                labels[use]=region
                m=np.median(x[use],axis=0)
                region_features[region]=m
                mean_phase=c[use].mean(0)
                shapes[region]=mean_phase
                coherence=np.abs(mean_phase)/abs(c[use]).mean(0)
                states[region].append((mean_phase,m[:,2],m[:,3]))
                for i,k in enumerate(h):
                    out.append(dict(tag=tag,ch=ch,region=region,harmonic=k,blocks=int(use.sum()),
                                    frequency_hz=m[i,0],amplitude_mv=1000*10**(m[i,1]/20),
                                    ratio_db=m[i,2],detune_hz=m[i,3],phase_deg=np.angle(mean_phase[i],deg=True),
                                    phase_coherence=coherence[i]))
            for i,k in enumerate(h):
                tracks.append(pd.DataFrame(dict(tag=tag,time_s=t,region=labels,harmonic=k,
                                               frequency_hz=f[:,i],amplitude_mv=abs(c[:,i])*1000,
                                               relative_phase_deg=np.angle(c[:,i],deg=True),
                                               ratio_db=ratio[:,i],detune_hz=detune[:,i])))
            for a,b in [("down_plateau","up_plateau"),("down_plateau","background"),("up_plateau","background")]:
                if a in shapes and b in shapes:
                    u,v=[shapes[k]/abs(shapes[k][0]) for k in (a,b)]
                    # Parseval on the retained Fourier series gives a normalized waveform RMS distance.
                    shape_rows.append(dict(tag=tag,ch=ch,first=a,second=b,
                                           rms_difference_over_A1=np.sqrt(.5*np.sum(abs(u-v)**2))))
            fp=[x for x in region_features if x.endswith("plateau")]
            if len(fp)==2:
                u=region_features["down_plateau"]-region_features["up_plateau"]
                for i,k in enumerate(h):
                    pairs.append(dict(tag=tag,ch=ch,harmonic=k,state="active",freq_hz=u[i,0],
                                      amplitude_db=u[i,1],ratio_db=u[i,2],detune_hz=u[i,3]))
            if bg_pairs:
                pseudo=[]
                pseudo_shapes=[]
                for a,b,d,e in bg_pairs:
                    j=(t-DT/2>=a)&(t+DT/2<=b);k=(t-DT/2>=d)&(t+DT/2<=e)
                    if j.any() and k.any():
                        pseudo.append(np.median(x[j],axis=0)-np.median(x[k],axis=0))
                        u,v=[c[mask].mean(0) for mask in (j,k)]
                        pseudo_shapes.append(np.sqrt(.5*np.sum(abs(u/abs(u[0])-v/abs(v[0]))**2)))
                if pseudo:
                    shape_rows.append(dict(tag=tag,ch=ch,first="background_pseudo_a",second="background_pseudo_b",
                                           rms_difference_over_A1=np.median(pseudo_shapes)))
                    u=np.median(pseudo,axis=0)
                    for i,k in enumerate(h):
                        pairs.append(dict(tag=tag,ch=ch,harmonic=k,state="background",freq_hz=u[i,0],
                                          amplitude_db=u[i,1],ratio_db=u[i,2],detune_hz=u[i,3]))
            for at,sign,state in events:
                u=step_fit(t,x.reshape(len(t),-1),at)
                if u is None:
                    continue
                for k,(fq,am,ra,de) in zip(h,u.reshape(len(h),4)):
                    steps.append(dict(tag=tag,ch=ch,harmonic=k,state=state,polarity=sign,time_s=at,
                                      freq_hz=fq,amplitude_db=am,ratio_db=ra,detune_hz=de))
        plots(ch,records,h,states)
        pd.concat(tracks,ignore_index=True).to_csv(DEST/f"ch{ch:02d}_tracks.csv",index=False,float_format="%.9g")
        print(f"CH{ch}: {len(records)} files plotted",flush=True)
    pd.DataFrame(out).to_csv(DEST/"state_spectra.csv",index=False)
    pairs=pd.DataFrame(pairs)
    steps=pd.DataFrame(steps)
    steps.to_csv(DEST/"edge_steps.csv",index=False)
    pairs.to_csv(DEST/"plateau_pairs.csv",index=False)
    pd.DataFrame(shape_rows).to_csv(DEST/"waveform_distances.csv",index=False)
    measures=["freq_hz","amplitude_db","ratio_db","detune_hz"]
    sv=steps.groupby(["tag","ch","harmonic","state","polarity"])[measures].median().reset_index()
    candidate_plot(sv)
    both=pd.concat([pairs.assign(contrast="plateau"),sv.assign(contrast=sv.polarity.map({-1:"down_edge",1:"up_edge"}))])
    summary=[]
    for (ch,h,contrast),g in both.groupby(["ch","harmonic","contrast"]):
        a=g[g.state=="active"];b=g[g.state=="background"]
        for q in measures:
            summary.append(dict(ch=ch,harmonic=h,contrast=contrast,metric=q,files=len(a),bg_files=len(b),
                                median=a[q].median(),minimum=a[q].min(),maximum=a[q].max(),
                                positive_files=int((a[q]>0).sum()),bg_median=b[q].median(),
                                bg_max_abs=b[q].abs().max()))
    pd.DataFrame(summary).to_csv(DEST/"changes_summary.csv",index=False)
    paths=[]
    for ch in PRIMARY+1:
        paths.append(f"<li>CH{ch}: " + " · ".join(
            f'<a href="ch{ch:02d}_{v}.png">{label}</a>' for v,label in
            [("frequency","频率"),("amplitude","幅值"),("phase_shape","相位波形与谐波比")])+
            f' · <a href="ch{ch:02d}_tracks.csv">轨迹 CSV</a></li>')
    (DEST/"index.html").write_text(
        "<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>普通通道周期结构</title>"
        "<h1>TC2 电池标定：普通通道周期结构</h1><ul>"+"".join(paths)+"</ul>"
        '<p><a href="changes_summary.csv">文件级变化表</a> · <a href="state_spectra.csv">状态物理量</a></p>',
        encoding="utf-8")


def candidate_plot(per_file):
    a=per_file[(per_file.ch==12)&(per_file.harmonic==11)&(per_file.polarity==1)]
    fig,ax=plt.subplots(figsize=(10,4),layout="constrained")
    tags=list(dict.fromkeys(a.tag))
    for state,color,label,offset in [("active",COLORS[2],"CH8 实际上跳",.13),
                                     ("background",COLORS[0],"背景伪上跳",-.13)]:
        g=a[a.state==state]
        ax.scatter([tags.index(v)+offset for v in g.tag],g.ratio_db,color=color,label=label,s=28)
    ax.axhline(0,color=".55",lw=.8)
    ax.set(xticks=range(len(tags)),xticklabels=tags,title="CH12：上跳附近第 11 阶幅值比的局部变化",
           xlabel="文件编号（混合文件可同时有实际与背景点）",ylabel=r"$Delta,20log_{10}(A_{11}/A_1)$ (dB)")
    ax.legend()
    ax.grid(axis="y",alpha=.2)
    fig.savefig(DEST/"ch12_h11_candidate.png",dpi=145)
    plt.close(fig)
