"""Read the specified tank directory and render the standard six diagnostic plots."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from html import escape
import json
from pathlib import Path

from plot_tc_duo_shape_pairs import ROOT, draw_row, plt
from shape_preprocess import read_tdms

RAW = Path("D:/Lab/raw/\u6c34\u4e0b\u4fe1\u53f7\u63a2\u6d4b/\u6c34\u6876\u591a\u901a\u9053\u6d4b\u8bd5\u6570\u636e")
OUT = ROOT / "experiments/202611_tank_e/multichannel_shape_panels"
CHASSIS = {"TC1": "1855C19", "TC2": "1B5105D"}


def summarize(path):
    tc = path.relative_to(RAW).parts[0]
    data = read_tdms(path)
    expected = [f"cDAQ9188-{CHASSIS[tc]}Mod{mod}/ai{ai}"
                for mod in (1,2,3) for ai in range(4)]
    assert data.channels == expected, "Unexpected channel mapping"
    return data


def render(job):
    index,path = job
    rel=path.relative_to(RAW)
    tc=rel.parts[0]
    record={"index":index,"source":rel.as_posix(),"group":rel.parent.as_posix(),"detector":tc}
    try:
        data=summarize(path)
        duration,mean,rms=data.duration_s,data.mean_mv,data.rms_mv
        figures=[]
        for first in range(0,12,4):
            span=f"CH{first+1}–CH{first+4}"
            fig,axes=plt.subplots(4,6,figsize=(19,10.4))
            try:
                for row,ch in zip(axes,range(first,first+4)):
                    draw_row(row,mean[:,ch],rms[:,ch],f"CH{ch+1}",
                             "#147883" if tc=="TC1" else "#a45327",report=False)
                    row[0].set_xlim(0,duration)
                    row[5].set_xlim(0,duration)
                fig.subplots_adjust(left=.065,right=.99,bottom=.09,top=.90,wspace=.46,hspace=.58)
                fig.suptitle(f"水桶多通道测试 | {rel.parent.as_posix()} | {span}",fontsize=14,y=.975)
                fig.supxlabel(f"{path.name} · {duration:.3f} s · {len(mean)} 个完整 0.1 s 窗；"
                              "各面板独立缩放，保留全部有效点。",fontsize=9,y=.025)
                filename=f"{index:03d}_{tc}_{path.stem[8:14]}_ch{first+1}_{first+4}.png"
                fig.savefig(OUT/filename,dpi=112)
                figures.append((span,filename))
            finally:
                plt.close(fig)
        return dict(record,duration_s=duration,windows=len(mean),figures=figures,
                    qc_status=data.qc_status,qc=data.qc)
    except (OSError, ValueError, RuntimeError, EOFError, KeyError, AssertionError) as e:
        return dict(record,error=f"{type(e).__name__}: {e}")


def write_index(records):
    blocks=[]
    previous=None
    for row in records:
        group=row["group"]
        if group!=previous:
            if previous is not None:
                blocks.append("</tbody></table>")
            blocks.append(f"<h2>{escape(group)}</h2><table><thead><tr><th>文件</th>"
                          "<th>时长 / 窗数</th><th>六图</th></tr></thead><tbody>")
            previous=group
        name=escape(Path(row["source"]).name)
        if "error" in row:
            blocks.append(f'<tr><td>{name}</td><td colspan="2">{escape(row["error"])}</td></tr>')
            continue
        links=" · ".join(f'<a href="{f}">{span}</a>' for span,f in row["figures"])
        blocks.append(f'<tr><td>{name}</td><td>{row["duration_s"]:.3f} s / {row["windows"]}</td>'
                      f'<td>{links}</td></tr>')
    blocks.append("</tbody></table>")
    okay=sum("error" not in r for r in records)
    html="""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>水桶多通道测试 · 六图索引</title>
<style>
body{font:16px/1.55 system-ui,sans-serif;max-width:1260px;margin:2rem auto;padding:0 1rem;color:#212d32}
table{border-collapse:collapse;width:100%;margin:1rem 0 1.8rem}
th,td{padding:.45rem .7rem;text-align:left;border-bottom:1px solid #dce2e2}
th{background:#edf5f4}a{color:#126977}h2{font-size:18px;overflow-wrap:anywhere}
</style>
<h1>水桶多通道测试数据 · 全部六图</h1>
<p>每份原始文件单独绘图，显示完整时间轴。每路 0.1 s 不重叠窗；各子图自动缩放，不隐藏极端点。</p>
<p>顺序图、一阶滞后图、直方图、正态概率图、ACF、窗内去均值 RMS。原始目录结构作为分组。</p>
"""+f"<p>完成 {okay} / {len(records)} 份，共 {okay*3} 张图。</p>"+"".join(blocks)+"</html>"
    (OUT/"index.html").write_text(html,encoding="utf-8")
    (OUT/"manifest.json").write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding="utf-8")


def main():
    OUT.mkdir(exist_ok=True)
    files=sorted(RAW.rglob("*.tdms"))
    assert files
    print(f"Found {len(files)} files: {dict(Counter(p.relative_to(RAW).parts[0] for p in files))}",flush=True)
    results=[]
    with ProcessPoolExecutor(max_workers=6) as pool:
        jobs=[pool.submit(render,job) for job in enumerate(files,1)]
        for task in as_completed(jobs):
            r=task.result()
            results.append(r)
            if "error" in r:
                print("ERROR",r["source"],r["error"],flush=True)
            if len(results)%10==0 or len(results)==len(files):
                print(f"Completed {len(results)}/{len(files)} records",flush=True)
    write_index(sorted(results,key=lambda r:r["index"]))
    if any("error" in r for r in results):
        raise SystemExit("One or more records could not be rendered; see index for details.")


if __name__=="__main__":
    main()
