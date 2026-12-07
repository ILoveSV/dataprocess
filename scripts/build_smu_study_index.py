"""Build a local report/gallery index and verify its evidence links."""
from html import escape
import json
from pathlib import Path

import markdown
import pandas as pd

from smu_feature_study import OUT


def main():
    inv=pd.read_csv(OUT/"inventory_qc.csv")
    source=(OUT/"README.md").read_text(encoding="utf-8")
    body=markdown.markdown(source,extensions=["tables","fenced_code"])
    figures=[
        ("新海试：短记录的因果状态回放","battery_causal_replay.png"),
        ("新海试：长记录的后段脉冲预测","battery_long_prediction.png"),
        ("新海试：慢电平与额外波动","battery_short_mean_rms.png"),
        ("背景：真实时间上的约50 Hz结构","background_periodic_structure.png"),
        ("旧盐水：幅值与背景的电压档趋势","voltage_response_and_background.png"),
        ("数字注入：历史背景下的条件回收","injection_curves.png"),
    ]
    gallery="<h2 id='figures'>关键图册</h2>"+"".join(
        f"<h3>{escape(label)}</h3><a href='{name}'><img loading='lazy' src='{name}' alt='{escape(label)}'></a>"
        for label,name in figures)
    gallery+="<h2>全部单通道六联图</h2><p>0.1 s真时间分窗；每条完整时间轴；原始异常点保留。</p>"
    for group,rows in inv.groupby("group"):
        links=[]
        for r in rows.itertuples():
            name=f"sixplots/{r.tag}.png"
            if not (OUT/name).is_file(): raise FileNotFoundError(name)
            links.append(f"<li><a href='{name}'>{escape(Path(r.path).name)}</a> ({r.duration_s:.2f} s)</li>")
        gallery+=f"<details><summary>{escape(group)}：{len(rows)}条</summary><ul>{''.join(links)}</ul></details>"
    array=pd.read_csv(OUT/"haishi_multichannel/records.csv")
    gallery+="<h2>新海试多通道六联图</h2>"
    for (detector,condition),rows in array.groupby(["detector","condition"]):
        gallery+=f"<details><summary>{escape(detector+' / '+condition)}：{len(rows)}条</summary><ul>"
        for r in rows.itertuples():
            links=[]
            for ch in (1,5,9):
                name=f"haishi_multichannel/sixplots/{r.tag}_ch{ch:02d}.png"
                if not (OUT/name).is_file(): raise FileNotFoundError(name)
                links.append(f"<a href='{name}'>CH{ch}–{ch+3}</a>")
            gallery+=f"<li>{escape(r.tag)}：{' · '.join(links)}</li>"
        gallery+="</ul></details>"
    html="""<!doctype html><html lang='zh-CN'><meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>单通道源表分析与海试样件补充</title><style>
body{font-family:'Microsoft YaHei',sans-serif;margin:32px auto;padding:0 20px;max-width:1120px;color:#242b30;line-height:1.7;background:#fff}
a{color:#086879}h1,h2,h3{line-height:1.4}h2{border-bottom:1px solid #cbd5d8;padding-top:22px}
table{border-collapse:collapse;width:100%;font-size:14px;display:block;overflow-x:auto}
td,th{padding:9px 12px;border:1px solid #ccd5d8;text-align:left}th{background:#edf4f5}img{max-width:100%;height:auto}
details{padding:8px 0;border-bottom:1px solid #ddd}summary{cursor:pointer}code{background:#f1f4f4;padding:2px 4px}
nav{padding:14px 0;border-bottom:2px solid #427680;position:sticky;top:0;background:white}p{overflow-wrap:anywhere}
</style><nav><a href='#figures'>先看图</a> · <a href='#report'>完整报告</a> · <a href='inventory_qc.csv'>元数据和质检</a></nav>"""
    html+=gallery+"<section id='report'>"+body+"</section></html>"
    (OUT/"index.html").write_text(html,encoding="utf-8")
    expected=inv.tag.to_list()
    assert len(expected)==len(set(expected))==161
    assert len(array)==26
    assert pd.read_csv(OUT/"read_errors.csv").empty
    assert inv.monotonic_time.all() and inv.sequential_point_within_repeat.all()
    checks=dict(single_channel_records=len(inv),new_tdms_records=len(array),
                single_sixplots=len(list((OUT/"sixplots").glob("*.png"))),
                array_sixplots=len(list((OUT/"haishi_multichannel/sixplots").glob("*.png"))),
                main_figures=[name for _,name in figures],read_errors=0)
    (OUT/"artifact_checks.json").write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(checks,ensure_ascii=False))


if __name__=="__main__": main()
