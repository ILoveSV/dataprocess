"""Generate the standard six-panel gallery for the November 17 saltwater tank."""
from concurrent.futures import ProcessPoolExecutor
import csv
from html import escape
from pathlib import Path

import numpy as np
from nptdms import TdmsFile

from plot_tc_duo_shape_pairs import ROOT, draw_row, plt
from shape_preprocess import read_cache

RAW = Path("D:/Lab/raw/raw/11.17\u52a0\u76d0")
BASE = ROOT / "experiments/20261117_needle"
OUT = BASE / "shape_panels"
FS = 400000
CHANNELS = 12


def render(case):
    source = Path(case["source"])
    td = TdmsFile.read_metadata(source)
    group, = td.groups()
    channels = group.channels()
    assert len(channels) == CHANNELS
    for i, ch in enumerate(channels):
        ni = f"cDAQ9188-1855C19Mod{i//4+1}/ai{i%4}"
        assert ch.properties.get("NI_ChannelName", ch.name) == ni
        assert np.isclose(ch.properties["wf_increment"]*FS,1)
        assert ch.properties["unit_string"].lower() == "volts"
    n = len(channels[0])
    assert all(len(ch)==n for ch in channels)
    duration = n/FS
    assert np.isclose(duration,float(case["duration_s"]))
    data=read_cache(BASE/"cache"/f'{case["case"]}.npz',"tank")
    assert np.isclose(duration,data.duration_s)
    assert data.channels == [ch.name for ch in channels]
    mean,rms=data.mean_mv,data.rms_mv
    windows=len(mean)
    tag = source.stem[8:14]
    clock = f"{tag[:2]}:{tag[2:4]}:{tag[4:6]}"
    position = {"N":"正北","NW":"西北"}[case["position"]]
    label = f'{clock} · {position} · {case["voltage_kv"]} kV'
    plots = []
    for first in range(0,CHANNELS,4):
        span = f"CH{first+1}–CH{first+4}"
        fig, axes = plt.subplots(4,6,figsize=(19,11),layout="constrained")
        for row,ch in zip(axes,range(first,first+4)):
            draw_row(row,mean[:,ch],rms[:,ch],f"CH{ch+1}","#147883")
            row[0].set_xlim(0,duration)
            row[5].set_xlim(0,duration)
        fig.suptitle(f"11 月 17 日 TC1 水塔加盐 | {label} | {span}",fontsize=16)
        fig.supxlabel(f"{source.name} · {duration:.3f} s · {windows} 个完整 0.1 s 窗；"
                      "各图自动缩放，保留尖峰与其他极端点。",fontsize=9)
        filename=f"{tag}_ch{first+1}_{first+4}.png"
        fig.savefig(OUT/filename,dpi=125)
        plt.close(fig)
        plots.append((span,filename))
    print(f"{tag}: {windows} windows x {CHANNELS} channels; 3 images",flush=True)
    return tag, label, duration, windows, plots


def write_index(records):
    rows = []
    for tag,label,duration,windows,plots in records:
        links = " · ".join(f'<a href="{file}">{span}</a>' for span,file in plots)
        rows.append(f"<tr><td>{escape(label)}</td><td>{duration:.3f} s</td>"
                    f"<td>{windows}</td><td>{links}</td></tr>")
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>11 月 17 日 TC1 水塔六图</title>
<style>
body{font:16px/1.55 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#212d32}
table{border-collapse:collapse;width:100%;margin:1.25rem 0}
th,td{padding:.5rem .7rem;text-align:left;border-bottom:1px solid #dce2e2}
th{background:#edf5f4} a{color:#126977}
</style>
<h1>11 月 17 日 TC1 水塔加盐 · 全部六图</h1>
<p>24 份记录，每份 12 个通道。按文件名时间排序；方向和标称电压沿用实验标签。</p>
<p>固定六列：顺序图、一阶滞后图、直方图、正态概率图、ACF、窗内 RMS。
统一 0.1 s 不重叠窗，独立自动缩放，不隐藏尖峰；末尾不足一窗不计算。</p>
<table><thead><tr><th>记录</th><th>时长</th><th>完整窗数</th><th>分图</th></tr></thead><tbody>
"""+"".join(rows)+"</tbody></table></html>"
    (OUT/"index.html").write_text(html,encoding="utf-8")


def main():
    OUT.mkdir(exist_ok=True)
    with (BASE/"records.csv").open(encoding="utf-8-sig",newline="") as f:
        cases=sorted(csv.DictReader(f),key=lambda r:Path(r["source"]).name)
    paths={Path(c["source"]) for c in cases}
    assert len(cases)==len(paths)==24 and paths==set(RAW.rglob("*.tdms"))
    with ProcessPoolExecutor(max_workers=2) as executor:
        records=list(executor.map(render,cases))
    assert len({p for *_,plots in records for _,p in plots})==72
    write_index(records)


if __name__=="__main__":
    main()
