"""Export whole early STOP folders to CSV and plot their complete-window shapes."""
from pathlib import Path

import numpy as np
import pyarrow as pa
from pyarrow import csv as arrow_csv
from nptdms import TdmsFile

if __package__:
    from .plot_tc_duo_shape_pairs import RAW, OUT, draw_row, plt
    from .shape_preprocess import FS, read_csv
    from .tdms_preflight import scan
else:
    from plot_tc_duo_shape_pairs import RAW, OUT, draw_row, plt
    from shape_preprocess import FS, read_csv
    from tdms_preflight import scan

DEST=Path("D:/Lab/results/early_pump_2m_stop")
HEADERS=["time",*[f"channel{i}" for i in range(1,13)]]
records = [
    ("06/17 TC1 CH1","0617/2m_0hz","TC1_20260617_2m_STOP","1855C19","#147883"),
    ("05/12 TC2 CH1","26.5.12/2m0hz","TC2_20260512_2m_STOP","1B5105D","#a45327"),
]


def folder_info(rel,chassis):
    return contiguous_volumes(RAW.parent/rel, chassis=chassis)


def contiguous_volumes(folder, *, chassis=None):
    paths=sorted(folder.glob("*.tdms"),key=lambda p:int(p.stem.rsplit("-",1)[1]))
    assert paths
    result=[]
    first=None
    count=0
    for i,path in enumerate(paths,1):
        assert int(path.stem.rsplit("-",1)[1])==i
        group,=TdmsFile.read_metadata(path).groups()
        channels=group.channels()
        if chassis is None:
            chassis=channels[0].properties["NI_ChannelName"].split("-",1)[1].split("Mod")[0]
        assert [c.properties["NI_ChannelName"] for c in channels]==[
            f"cDAQ9188-{chassis}Mod{mod}/ai{ai}" for mod in (1,2,3) for ai in range(4)]
        assert all(np.isclose(c.properties["wf_increment"]*FS,1) and
                   c.properties["unit_string"].lower()=="volts" for c in channels), path
        start=channels[0].properties["wf_start_time"]
        if first is None:
            first=start
        assert start-first==np.timedelta64(round(count/FS*1e6),"us"), f"Segment timing mismatch: {path}"
        result.append((path,len(channels[0])))
        count+=len(channels[0])
    return result,count


def export(info,out, *, quality=None):
    for path,_ in info:
        checks=list(scan(path))
        if quality is not None:
            quality.extend(checks)
        assert len(checks)==12 and all(r["integrity_ok"] and r["time_compatible"] for r in checks),path
    schema=pa.schema([(name,pa.float64()) for name in HEADERS])
    partial=out.with_suffix(".csv.partial")
    count=0
    with partial.open("xb") as f:
        f.write(b"\xef\xbb\xbf")
        with arrow_csv.CSVWriter(f,schema) as writer:
            for path,length in info:
                with TdmsFile.open(path) as td:
                    group,=td.groups()
                    for block in td.data_chunks():
                        samples=[v[:] for v in block[group.name].channels()]
                        assert len(samples)==12 and len(set(map(len,samples)))==1
                        n=len(samples[0])
                        time=np.round(np.arange(count,count+n,dtype=float)/FS,9)
                        values=[time,*[np.round(x.astype(float),9) for x in samples]]
                        writer.write_batch(pa.record_batch(values,schema=schema))
                        count+=n
                print(f"{out.stem}: {path.name} completed, {count:,} rows",flush=True)
    assert count==sum(n for _,n in info)
    partial.rename(out)
    return count


def read_windows(path,expected):
    data=read_csv(path,columns=["channel1"])
    assert round(data.duration_s*FS)==expected
    return data.mean_mv[:,0],data.rms_mv[:,0]


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    fig,axes=plt.subplots(2,6,figsize=(19,6),layout="constrained")
    labels=[]
    for row,(title,rel,key,chassis,color) in zip(axes,records):
        info,total=folder_info(rel,chassis)
        path=DEST/f"{key}.csv"
        if not path.exists():
            export(info,path)
        m,r=read_windows(path,total)
        draw_row(row,m,r,title,color)
        row[0].set_xlim(0,total/FS)
        row[5].set_xlim(0,total/FS)
        labels.append(f"{title}：{len(info)} 文件，{total/FS:.3f} s，{len(m)} 窗")
        print(f"{path}: verified {total:,} rows, {path.stat().st_size:,} bytes",flush=True)
    fig.suptitle("早期水泵整组对照 | 标称 2 m · 通电停机",fontsize=16)
    fig.supxlabel("各目录合并为一份全通道 CSV；0.1 s 完整窗全部保留，各面板独立自动缩放。\n"
                  +"  |  ".join(labels),fontsize=9)
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT/"early_tc_pump_2m_stop_full.png",dpi=145)
    plt.close(fig)


if __name__=="__main__":
    main()
