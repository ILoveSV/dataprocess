"""Generate the November 25 six-panel galleries from the full-rate window cache."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from html import escape
import json
from pathlib import Path

import numpy as np
import pandas as pd

from haishi_20261125_battery_narrowband import DEST
from shape_plots import draw_row, plt

OUT = DEST / "shape_panels"
SPANS = [(1, 4), (5, 8), (9, 12)]


def images_for(tag):
    return [f"{tag}_ch{lo:02}_{hi:02}.png" for lo, hi in SPANS]


def plot_record(task):
    r, edges, redo = task
    tag = r["tag"]
    filenames = images_for(tag)
    with np.load(DEST / "cache" / f"{tag}.npz") as data:
        dc, rms = (data[k] * 1000 for k in ("dc", "rms"))
    assert dc.shape == rms.shape == (r["n_100ms"], 12)
    assert np.isfinite(dc).all() and np.isfinite(rms).all()
    color = "#805844" if r["background"] else "#176986"
    mark = "独立空白" if r["background"] else "激励记录"
    for (lo, hi), name in zip(SPANS, filenames):
        path = OUT / name
        if path.exists() and not redo:
            continue
        fig, axes = plt.subplots(4, 6, figsize=(19, 10.5))
        fig.subplots_adjust(left=.053, right=.988, top=.90, bottom=.09, wspace=.38, hspace=1.0)
        for row, ch in zip(axes, range(lo, hi + 1)):
            draw_row(row, dc[:, ch - 1], rms[:, ch - 1], f"CH{ch}", color, report=False)
            for i in (0, 5):
                row[i].set_xlim(0, r["duration"])
                if edges is not None:
                    row[i].axvspan(*edges, color=color, alpha=.13, lw=0)
        fig.suptitle(f"11 月 25 日海试样件 | {r['device']} | {tag[-6:]} | CH{lo:02}–CH{hi:02} | {mark}\n"
                     f"{r['condition']}", fontsize=14)
        ref = "阴影为 CH8 标出的第一段激励" if edges is not None else "不绘制推测的通断时刻"
        fig.text(.5, .02, f"完整记录 {r['duration']:.3f} s | {len(dc)} 个完整 0.1 s 窗 | 自适应纵轴，保留全部完整窗 | {ref}",
                 ha="center", fontsize=9)
        fig.savefig(path, dpi=115)
        plt.close(fig)
    return tag


def sections(records):
    bins = {}
    for r in records:
        bins.setdefault((r["device"], r["condition"], r["background"]), []).append(r)
    for index, ((device, cond, blank), rr) in enumerate(bins.items()):
        label = f"{device} | {cond} | {'独立空白' if blank else '激励记录'} | {len(rr)} 条"
        yield index, label, rr


def write_index(records):
    toc, groups = [], []
    for i, label, rr in sections(records):
        toc.append(f'<li><a href="#g{i}">{escape(label)}</a></li>')
        lines = []
        for r in rr:
            tag = r["tag"]
            t = f"{tag[8:10]}:{tag[10:12]}:{tag[12:14]}"
            links = " · ".join(f'<a href="{file}">CH{lo:02}–CH{hi:02}</a>'
                               for (lo, hi), file in zip(SPANS, images_for(tag)))
            status = "本机原始名称匹配" if r["local"] else "历史缓存"
            lines.append(f'<tr><td>{t}</td><td>{r["duration"]:.3f} s</td>'
                         f'<td>{r["n_100ms"]}</td><td>{status}</td><td>{links}</td></tr>')
        groups.append(f'<section id="g{i}"><h2>{escape(label)}</h2><table>'
                      '<thead><tr><th>记录时间</th><th>时长</th><th>0.1 s 窗</th><th>来源</th><th>全部通道</th></tr></thead>'
                      f'<tbody>{"".join(lines)}</tbody></table></section>')
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>2026-11-25 海试样件 | 全通道六联图</title>
<style>
body{font:16px/1.55 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#222e35}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:.4rem;border-bottom:1px solid #dfebec}
th{background:#ebf5f4}h2{font-size:1.1rem}section{margin:2rem 0}a{color:#14657b}
</style><h1>11 月 25 日海试样件 | 全通道六联图</h1>
<p>按原目录工况分组。保留原电压标签，不推定命名有冲突的实际电压。
每张图 4 个通道、每通道一排。六列依次为顺序、滞后、直方、正态概率、ACF 和窗内 RMS。
前五列由 0.1 s 窗均值计算，最后一列为各窗去均值 RMS。</p>
""" + f"<p>{len(records)} 条记录 | {len(toc)} 组 | {3*len(records)} 张图</p>" + "<ul>" + "".join(toc) + "</ul>" + "".join(groups)
    (OUT / "index.html").write_text(html, encoding="utf8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--redo", action="store_true")
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)
    records = json.loads((DEST / "inventory.json").read_text("utf8"))
    assert len({r["tag"] for r in records}) == len(records)
    records.sort(key=lambda r: (not r["condition"].startswith("右前方/TC2/"),
                                r["condition"].replace("/空白背景", ""),
                                r["background"], r["tag"]))
    paths = {p.stem[:14]:p for p in Path("D:/Lab/raw/海试样件").rglob("20261125*.tdms")}
    for r in records:
        local = paths.get(r["tag"])
        cache = json.loads((DEST / "cache" / (r["tag"] + ".json")).read_text("utf8"))
        assert all(r[key] == cache[key] for key in ("tag", "condition", "names", "bytes", "duration"))
        r["n_100ms"] = cache["n_100ms"]
        r["local"] = bool(local and local.name == Path(r["source"]).name and local.stat().st_size == r["bytes"])
    old = pd.read_csv(DEST / "42k_by_file_channel.csv", dtype={"tag": str})
    old = old[(old.channel == 8) & ~old.clean & (old.reference == "CH8_DC")]
    edges = {r.tag:(r.switch0_s,r.switch1_s) for r in old.itertuples()}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, tag in enumerate(pool.map(plot_record, [(r, edges.get(r["tag"]), args.redo)
                                                       for r in records]), 1):
            if i % 10 == 0 or i == len(records):
                print(f"Completed {i}/{len(records)} files (last {tag})", flush=True)
    assert all((OUT / f).stat().st_size > 1000 for r in records for f in images_for(r["tag"]))
    write_index(records)
    pd.DataFrame(records).drop(columns="names").to_csv(OUT / "manifest.csv", index=False, encoding="utf-8-sig")
    print(f"{len(records)} files, {sum(r['background'] for r in records)} blanks, "
          f"{sum(r['local'] for r in records)} available locally")


if __name__ == "__main__":
    main()
