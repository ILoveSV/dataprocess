"""Date-grouped replay of power features from the pump six-plot audit."""
from pathlib import Path
from html import escape
import json

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import RobustScaler

from pump_expand_quality import OUT, ROOT


def existing_health(meta):
    if meta["date"]=="20260921":
        for path in (ROOT/"experiments/20260921_switching/cache").glob("g*.npz"):
            with np.load(path) as cache:
                d=json.loads(cache["meta"].item())
            if Path(d["source"]).name==meta["file"]:
                return [c["channel_index"] for c in d["quality"]
                        if c["automatic_bad"] or c["automatic_suspect"]]
        raise ValueError(meta["file"])
    if meta["date"][:6]!="202611":
        return []
    marker=ROOT/"experiments"/f"{meta['date']}_pump"/"cache"
    for path in marker.glob("*/metadata.json"):
        data=json.loads(path.read_text(encoding="utf-8"))
        if Path(data["source"]).name==meta["file"]:
            return [c["channel_index"] for c in data["health"] if c["automatic_bad"] or c["automatic_suspect"]]
    raise ValueError(meta["file"])


def load():
    expected=pd.read_csv(OUT/"inventory.csv",dtype=str)
    files=list((OUT/"records").glob("*.json"))
    assert len(files)==len(expected), (len(files), len(expected))
    inventory=[];channels=[];data=[]
    for path in files:
        m=json.loads(path.read_text(encoding="utf-8"))
        for q in m.pop("qc"):
            channels.append(dict(id=m["id"],file=m["file"],date=m["date"],**q))
        inventory.append(m)
        if m["status"]!="provisional_pass":
            continue
        assert path.with_suffix(".png").is_file()
        z=pd.read_csv(path.with_suffix(".csv"))
        z=z[~z.ch.isin(existing_health(m))]
        data.append(z.assign(**{k:v for k,v in m.items() if k not in z}))
    pd.DataFrame(inventory).to_csv(OUT/"record_qc.csv",index=False)
    pd.DataFrame(channels).to_csv(OUT/"channel_qc.csv",index=False)
    headings=[]
    def cell(v):return "<td>"+escape(str(v))+"</td>"
    for day,group in pd.DataFrame(inventory).sort_values(["date","file"]).groupby("date"):
        headings.append(f"<h2>{day}</h2><table><thead><tr><th>记录</th><th>组</th><th>工况</th><th>状态</th><th>图</th></tr></thead><tbody>")
        for m in group.itertuples():
            plot=f"records/{m.id}.png"
            link=f'<a href="{plot}">六联图</a>' if (OUT/plot).is_file() else "未生成"
            headings.append("<tr>"+cell(m.file)+cell(m.folder)+cell(m.condition)+cell(m.status)+"<td>"+link+"</td></tr>")
        headings.append("</tbody></table>")
    (OUT/"six_plot_index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>水泵六联图核验</title>"
        "<style>body{font:15px system-ui;margin:28px}td,th{padding:3px 10px;text-align:left}tr:nth-child(even){background:#eee}</style>"
        "<h1>水泵逐文件六联图</h1><p>provisional_pass 表示程序质检通过，不等于人工签核。"
        "CH5、CH6、CH7 各一排；实际特征还须有两条合格通道和可用参考。</p>"+"\n".join(headings),encoding="utf-8")
    return pd.concat(data,ignore_index=True)


def features(d):
    d["cal"]=False
    dynamic=d.condition.eq("DYNAMIC")
    d.loc[dynamic&d.center_s.isin([7.5,12.5])&d.state.eq("STOP"),"cal"]=True
    static_stop=d.condition.eq("STOP")&~dynamic
    fragmented=static_stop&d.date.eq("20260512")
    for _,g in d[fragmented].groupby("reference"):
        chosen=sorted(g.file.unique())[:4]
        d.loc[g[g.file.isin(chosen)].index,"cal"]=True
    for _,g in d[static_stop&~fragmented].groupby("file"):
        chosen=sorted(g.center_s.unique())[:2]
        d.loc[g[g.center_s.isin(chosen)].index,"cal"]=True
    d["ref_key"]=np.where(dynamic,"dynamic|"+d.file,"static|"+d.reference)
    ref=d[d.cal].groupby(["ref_key","ch","band"])[["raw","clean"]].agg(["median","count"])
    keep=ref.xs("count",axis=1,level=1).ge(2).all(axis=1)
    ref=ref.loc[keep].xs("median",axis=1,level=1).add_suffix("_baseline")
    d.loc[(d.date.str.startswith("202611"))&d.center_s.lt(17.5),"cal"]=True
    d=d.join(ref,on=["ref_key","ch","band"])
    for branch in ("raw","clean"):
        d[branch+"_delta"]=d[branch]-d[branch+"_baseline"]
    power=["raw","clean","raw_delta","clean_delta"]
    ids=["date","detector","unit","file","state","center_s","condition"]
    e=d[~d.cal].dropna(subset=["raw_baseline"]).groupby(ids+["band"])
    wide=e[power].median().join(e.ch.nunique().rename("n_channels")).unstack()
    have=wide["n_channels"].ge(2).all(axis=1)
    wide=wide[have].copy()
    wide.columns=[f"{k}_{i}" for k,i in wide.columns]
    w=wide.reset_index()
    w["run"]=w.state.str.contains("30|50").astype(int)
    w["kind"]=np.where(w.condition.eq("DYNAMIC"),"dynamic",np.where(w.state.eq("BG"),"pure_background","fixed"))
    assert set(w.detector)=={"TC1","TC2"}
    w.to_csv(OUT/"array_windows.csv",index=False)
    for detector,group in w.groupby("detector"):
        target=OUT/detector
        target.mkdir(exist_ok=True)
        group.to_csv(target/"array_windows.csv",index=False)
    return w


def weights(t):
    count=t.groupby(["date","unit","run"]).run.transform("size")
    count2=t[["date","unit","run"]].drop_duplicates().groupby("run").size()
    out=1/(count*t.run.map(count2))
    return out*len(out)/out.sum()


def evaluate(pool):
    rows=[];predictions=[]
    for name, subset in pool.groupby("detector"):
        for day, test in subset.groupby("date"):
            train=subset[subset.date.ne(day)]
            if train.run.nunique()<2 or test.run.nunique()<2:
                continue
            for branch in ("raw","clean","raw_delta","clean_delta"):
                fields=[f"{branch}_{b}" for b in range(3)]
                scaler=RobustScaler().fit(train[fields])
                model=LogisticRegression(C=1,max_iter=1000).fit(scaler.transform(train[fields]),train.run,
                                                              sample_weight=weights(train))
                p=test[["date","detector","unit","file","state","center_s","kind","run"]].copy()
                p["score"]=model.predict_proba(scaler.transform(test[fields]))[:,1]
                p["prediction"]=p.score.ge(.5)
                p["branch"]=branch;p["pool"]=name
                predictions.append(p)
                p["correct"]=p.prediction.eq(p.run)
                unit=p.groupby(["unit","run"]).correct.mean().groupby("run").mean()
                positives=p[p.run.eq(1)];stopped=p[p.run.eq(0)]
                full=stopped[stopped.kind.eq("fixed") & ~stopped.state.eq("BG")]
                rows.append(dict(pool=name,date=day,branch=branch,test_units=p.unit.nunique(),
                                 run_correct=int(positives.correct.sum()),run_n=len(positives),
                                 stop_correct=int(stopped.correct.sum()),stop_n=len(stopped),
                                 full_stop_false=int((~full.correct).sum()),full_stop_n=len(full),
                                 unit_balanced_accuracy=unit.mean(),auc=roc_auc_score(p.run,p.score)))
    out=pd.DataFrame(rows)
    prediction_table=pd.concat(predictions,ignore_index=True)
    assert prediction_table.pool.eq(prediction_table.detector).all()
    out.to_csv(OUT/"leave_day_out.csv",index=False)
    prediction_table.to_csv(OUT/"predictions.csv",index=False)
    for name,group in out.groupby("pool"):
        group.to_csv(OUT/name/"leave_day_out.csv",index=False)
        prediction_table[prediction_table.pool.eq(name)].to_csv(OUT/name/"predictions.csv",index=False)
    print(out.query("branch=='clean_delta'").round(3).to_string(index=False))
    from shape_plots import plt
    fig,axes=plt.subplots(1,2,figsize=(11.4,4.2),layout="constrained",sharey=True)
    for ax,(k,g) in zip(axes,out.groupby("pool",sort=False)):
        order=sorted(g.date.unique())
        for name,color,label in [("raw_delta","#AD5C35","原始相对"),("clean_delta","#16756D","去梳相对")]:
            z=g[g.branch.eq(name)].set_index("date").reindex(order)
            ax.plot(range(len(order)),z.unit_balanced_accuracy*100,"o-",color=color,label=label)
        ax.axhline(50,color="#606976",ls="--",lw=.9)
        ax.set(title=f"{k} 独立训练与验证",ylim=(0,103),
               xticks=range(len(order)),xticklabels=[d[4:6]+"."+d[6:] for d in order],xlabel="留出测试日期")
        ax.legend(frameon=False)
    axes[0].set_ylabel("按采集单元汇总的平衡准确率 (%)")
    fig.suptitle("已标注水泵记录：按设备分开逐日留出",fontsize=13)
    fig.savefig(OUT/"leave_day_out.png",dpi=155)
    plt.close(fig)


if __name__=="__main__":
    evaluate(features(load()))
