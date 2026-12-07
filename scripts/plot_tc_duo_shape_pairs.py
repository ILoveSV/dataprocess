"""Six-panel shape comparisons for same-position August 6 pump records."""
import json
from pathlib import Path

import numpy as np
from nptdms import TdmsFile

if __package__:
    from .shape_plots import draw_row, plt
    from .shape_preprocess import read_cache
else:
    from shape_plots import draw_row, plt
    from shape_preprocess import read_cache

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "experiments/20260806"
RAW = Path("D:/Lab/raw/raw/26.8.6")
OUT = ROOT / "analysis/shape_gallery"


def load(case):
    archive = EXPERIMENT / "exact_archive" / case["case_id"]
    meta = json.loads((archive / "metadata.json").read_text("utf-8"))
    suffix = case["folder"].split("\\")[-2:]
    path = RAW.joinpath(*suffix, Path(meta["source_path"]).name)
    assert (archive / "COMPLETE").exists()
    assert path.stat().st_size == meta["source_size_bytes"]
    original = TdmsFile.read_metadata(path)
    channels = original.groups()[0].channels()
    matches = [c for c in channels if c.properties.get("NI_ChannelName","").endswith("Mod1/ai0")]
    ch, = matches
    col = meta["channel_names"].index(ch.properties["NI_ChannelName"])
    assert len(ch) == meta["sample_count"] and np.isclose(ch.properties["wf_increment"],1/400000)
    assert ch.properties["unit_string"].lower() == "volts"
    data=read_cache(archive / "envelopes.npz","archive")
    m,rms=data.mean_mv[:,col],data.rms_mv[:,col]
    assert len(m)==len(rms)==len(ch)//40000
    assert np.isfinite(m).all() and np.isfinite(rms).all()
    return m,rms,path


def main():
    cases=json.loads((EXPERIMENT/"analysis_manifest.json").read_text("utf-8"))["cases"]
    groups=[("background","纯背景","bg"),("vfd_stop","通电停机","stop"),
            ("30hz","30 Hz 运行 · 4 kHz 载波","run30"),
            ("50hz","50 Hz 运行 · 4 kHz 载波","run50")]
    OUT.mkdir(exist_ok=True)
    for condition,label,key in groups:
        fig,axes=plt.subplots(2,6,figsize=(19,6),layout="constrained")
        sources=[]
        for row,tc,color in zip(axes,("TC1","TC2"),("#147883","#a45327")):
            case, = (c for c in cases if c["experiment"]=="duo" and c["position"]=="A"
                     and c["condition"]==condition and c["detector"]==tc)
            m,rms,path=load(case)
            draw_row(row,m,rms,f"{tc} CH1",color)
            sources.append(f"{tc} {path.name}")
        fig.suptitle(f"8 月 6 日水泵换位实验 | A 位置 | {label}",fontsize=16)
        fig.supxlabel("每窗 0.1 s；各面板独立自动缩放，完整窗全保留。前五列用窗均值，第六列用去均值 RMS。\n"
                      +"  |  ".join(sources),fontsize=9)
        fig.savefig(OUT/f"duo_shape_{key}.png",dpi=145)
        plt.close(fig)


if __name__ == "__main__":
    main()
