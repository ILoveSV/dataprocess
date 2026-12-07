"""Create the fixed six-panel gallery for every November 20 battery channel."""
from html import escape
import json
from os.path import commonpath
from pathlib import Path

from plot_tc_duo_shape_pairs import ROOT, draw_row, plt
from shape_preprocess import read_cache

BASE = ROOT / "analysis/battery_20261120"
OUT = BASE / "shape_panels"
CHANNELS = 12


def main():
    OUT.mkdir(exist_ok=True)
    cases = sorted(json.loads((BASE / "inventory.json").read_text("utf-8")),
                   key=lambda row: row["tag"])
    sources = {Path(r["source"]) for r in cases}
    assert len(cases) == len(sources) == 13
    assert set(Path(commonpath(sources)).rglob("*.tdms")) == sources
    table, sections = [], []
    for i, case in enumerate(cases, 1):
        tag = case["tag"]
        clock = f"{tag[:2]}:{tag[2:4]}:{tag[4:]}"
        group = case["group"]
        name = Path(case["source"]).name
        duration = case["duration_s"]
        data = read_cache(BASE / "cache" / f"{tag}.npz","battery",duration)
        mean,rms=data.mean_mv,data.rms_mv
        windows=len(mean)
        assert len(data.channels)==CHANNELS
        images = []
        links = []
        for first in range(0, CHANNELS, 4):
            span = f"CH{first+1}–CH{first+4}"
            fig, axes = plt.subplots(4, 6, figsize=(19, 11), layout="constrained")
            for row, ch in zip(axes, range(first, first+4)):
                draw_row(row, mean[:, ch], rms[:, ch], f"CH{ch+1}", "#147883")
                row[0].set_xlim(0, duration)
                row[5].set_xlim(0, duration)
            fig.suptitle(f"11 月 20 日 TC2 电池标定 · 2 m | {clock} · {group} | {span}", fontsize=16)
            fig.supxlabel(f"{name} · 记录 {duration:.3f} s · {windows} 个完整 0.1 s 窗。"
                          "各面板自动缩放，不省略极端点。", fontsize=9)
            filename = f"{tag}_ch{first+1}_{first+4}.png"
            fig.savefig(OUT / filename, dpi=125)
            plt.close(fig)
            links.append(f'<a href="{filename}">{span}</a>')
            images.append(f'<figure><a href="{filename}"><img src="{filename}" '
                          f'loading="lazy" alt="{clock} {span}"></a><figcaption>{span}</figcaption></figure>')
        label = f"{i:02d} · {clock} · {escape(group)}"
        table.append(f'<tr><td><a href="#r{tag}">{label}</a></td><td>{duration:.3f} s</td>'
                     f'<td>{windows}</td><td>{" · ".join(links)}</td></tr>')
        sections.append(f'<details id="r{tag}"><summary>{label} · {windows} 窗</summary>'
                        f'<p>{escape(name)}</p>{"".join(images)}</details>')
        print(f"{tag}: {windows} windows x 12 channels; 3 images", flush=True)
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>11 月 20 日电池标定六图</title>
<style>
body{font:16px/1.55 system-ui,sans-serif;max-width:1560px;margin:2rem auto;padding:0 1rem;color:#212d32}
table{border-collapse:collapse;width:100%;margin:1.25rem 0}
th,td{padding:.5rem .7rem;text-align:left;border-bottom:1px solid #dce2e2}
th{background:#edf5f4} a{color:#126977} details{border-bottom:1px solid #dce2e2;padding:.6rem 0}
summary{cursor:pointer} img{width:100%;height:auto} figure{margin:1rem 0}
</style>
<h1>11 月 20 日 TC2 电池标定 · 所有六图</h1>
<p>13 份采集，每份 12 路，每路一排。固定六列：顺序、滞后、直方、正态概率、ACF、窗内 RMS。</p>
<p>窗口统一 0.1 s，各图独立自动缩放，完整窗和极端点全部保留。
从表中直接打开对应通道图，或展开下方记录。分组沿用原目录，开关时刻不作同步真值。</p>
<table><thead><tr><th>记录（文件名时间）</th><th>原记录时长</th><th>完整窗数</th><th>分图</th></tr></thead><tbody>
""" + "".join(table) + "</tbody></table>" + "".join(sections) + "</html>"
    (OUT / "index.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    main()
