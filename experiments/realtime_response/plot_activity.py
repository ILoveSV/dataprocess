"""Plot the measured event clock for all 3 m records and their blanks."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("report_dir",type=Path)
    root=ap.parse_args().report_dir
    d=pd.read_csv(root/"activity_independent_3m.csv")
    d["device"]=d.source.map(lambda v:"TC1" if "TC1_左前方" in v else "TC2")
    d=d.sort_values(["device","group","source"],ascending=[True,False,True]).reset_index(drop=True)
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax=plt.subplots(figsize=(11.5,6.1),layout="constrained")
    left=[]
    for i,r in enumerate(d.itertuples()):
        events=json.loads(r.events_json)
        ax.hlines(i,0,r.evaluated_s,color="#c2c6ca",lw=.7)
        ax.scatter(events["pulse_clusters"],[i]*len(events["pulse_clusters"]),color="#507b87",s=11)
        if pd.notna(r.confirmed_s):
            ax.scatter(r.confirmed_s,i,marker=">",s=56,color="#af3939",zorder=4)
        if pd.notna(r.first_release_s):
            ax.scatter(r.first_release_s,i,marker="<",s=46,color="#3b6b48",zorder=4)
        left.append(f"{r.device} {'16 V' if r.group.endswith('excited') else '空白'}  {Path(r.source).name[8:14]}")
    ax.axvspan(4,10,color="#5d8c96",alpha=.08)
    ax.set(title="11 月 30 日·3 m | 用同距离独立空白标定后的同步脉冲串",
           yticks=range(len(d)),yticklabels=left,xlabel="文件内时间 (s)")
    ax.invert_yaxis()
    fig.text(.5,.006,"灰线：评估时长；蓝点：脉冲簇；红三角：首段确认；绿三角：首段静默后退出。不是同步电源时标。",
             ha="center",fontsize=9)
    fig.savefig(root/"activity_3m.png",dpi=165)
    plt.close(fig)


if __name__=="__main__":
    main()
