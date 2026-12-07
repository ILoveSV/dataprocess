"""Plot expanded raw and cached evidence, without mixing their denominators."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


def paint(ax,names,headings,pairs,title):
    v=np.array([[a/b if b else np.nan for a,b in row] for row in pairs])
    cmap=plt.colormaps["Reds"].copy()
    cmap.set_bad("#d9dcde")
    im=ax.imshow(v,vmin=0,vmax=1,cmap=cmap,aspect="auto")
    ax.set(xticks=range(len(headings)),xticklabels=headings,yticks=range(len(names)),
           yticklabels=names,title=title)
    for i,j in np.ndindex(v.shape):
        a,b=pairs[i][j]
        ax.text(j,i,f"{a}/{b}" if b else "未评估",ha="center",va="center",
                color="white" if v[i,j]>.58 else "#28282a")
    return im


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    root=p.parse_args().folder
    m=pd.read_csv(root/"all_local_morphology.csv")
    s=pd.read_csv(root/"expanded_archive/spectral_group_audit.csv",dtype={"day":str})
    groups=[
        ("水塔 15 kV",m.group.eq("tank_15kv")),
        ("水塔 5/10 kV",m.group.isin(["tank_5kv","tank_10kv"])),
        ("11.25 海试高档",m.group.isin(["sea_16V","sea25_TC1_high_label"])),
        ("11.25 海试 8 V",m.group.eq("sea25_TC1_8V")),
        ("11.30 海试 1.6 m",m.group.str.endswith("1.6m_16V")),
        ("11.30 海试 3 m",m.group.str.endswith("_3m_16V")),
        ("海试独立空白",m.group.str.endswith("blank"))]
    raw_pairs=[]
    raw_rows=[]
    raw_keys=["pulse","dip","train","pulse_only_pattern"]
    for name,selector in groups:
        z=m[selector & m.assessed_s.gt(0)]
        raw_pairs.append([(int(z[k].gt(0).sum()),len(z)) for k in raw_keys])
        raw_rows.append({"group":name,"assessed":len(z)}|{k:j[0] for k,j in zip(raw_keys,raw_pairs[-1])})
    pd.DataFrame(raw_rows).to_csv(root/"raw_group_hits.csv",index=False,encoding="utf-8-sig")
    filters=[("11.25 8 V / 1.6 m",s["class"].eq("weak_8V_1.6m")),
             ("11.25 8 V / 4 m",s["class"].eq("weak_8V_4m")),
             ("11.30 16 V / 1.6 m",s["class"].eq("angle_16V")),
             ("25/30 日独立空白",s["class"].eq("independent_blank"))]
    spec_pairs=[]
    for name,selector in filters:
        d=s[selector].sum(numeric_only=True)
        spec_pairs.append([(int(d[k]),int(d["any_eval" if k=="any_narrow" else "ch6_eval"]))
                            for k in ("any_narrow","ch6_narrow","ch6_peak","ch6_co_gain")])
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":10})
    fig,axes=plt.subplots(1,2,figsize=(13.8,5.2),layout="constrained")
    paint(axes[0],[n for n,_ in groups],["同步瞬态","反复下冲","同步脉冲串","孤立瞬态型"],raw_pairs,
          "A  原始波形审计")
    im=paint(axes[1],[n for n,_ in filters],["任意路单带","CH6 单带","CH6 严格峰型","CH6 邻带共增"],spec_pairs,
             "B  历史频谱缓存复核")
    fig.colorbar(im,ax=axes[1],shrink=.85,label="触发率")
    fig.suptitle("扩大数据集后的响应判据对照",fontsize=16)
    fig.supxlabel("每格为触发记录数 / 可评估记录数。左右可能包含同一记录，不相加；不是物理源分类准确率。")
    fig.savefig(root/"expanded_evidence.png",dpi=175)
    plt.close(fig)


if __name__=="__main__":
    main()
