"""Inventory, pair and stream both receivers from the floor-five campaign."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import re

from nptdms import TdmsFile
import pandas as pd

from analyze_lateral_20261203 import ROOT, FS, extract

OUT=Path(__file__).resolve().parents[1]/"analysis/floor5_20261203"


def metadata(p):
    dev,batch,*parts=p.relative_to(ROOT).parts
    exp="AM16" if batch in ("方位实验","方位实验1-16v-1.4m") else "PM20"
    dirs=parts[:-1]
    static=re.fullmatch(r"-?\d+m",dirs[0].lower()) is not None
    bg=any("背景" in t for t in dirs)
    if static:
        label=dirs[0].lower()
    else:
        label=dirs[0].replace("移动","").replace("m","").replace("M","")
        endpoints=re.findall(r"^(-?\d+)[~—–\-](-?\d+)$",label)
        label=">".join(endpoints[0]) if endpoints else label
    kind=("background" if bg else "static" if static else "periodic" if exp=="AM16" or "间断" in dirs
          else "continuous")
    chans=[c for g in TdmsFile.read_metadata(p).groups() for c in g.channels()]
    if not chans:
        return dict(file=p.stem,path=str(p),device=dev,session=exp,kind="empty",label=label)
    c=chans[0]
    return dict(file=p.stem,path=str(p),device=dev,session=exp,kind=kind,label=label,
                start=pd.Timestamp(c.properties["wf_start_time"]),duration=len(c)*c.properties["wf_increment"])


def convert(r):
    cache=OUT/"cache"/(r.file+".pkl")
    qc=OUT/"cache"/(r.file+".json")
    if not cache.exists():
        d,q=extract(Path(r.path),r.device)
        d.to_pickle(cache)
        qc.write_text(json.dumps(q,ensure_ascii=False),encoding="utf-8")
    return r.file


def main():
    (OUT/"cache").mkdir(parents=True,exist_ok=True)
    d=pd.DataFrame([metadata(p) for p in sorted(ROOT.rglob("*.tdms"))])
    d.to_csv(OUT/"inventory.csv",index=False,encoding="utf-8-sig")
    order={"continuous":0,"periodic":1,"background":2,"static":3}
    erro=[]
    with ThreadPoolExecutor(max_workers=2) as ex:
        jobs=list(d[d.kind.ne("empty")].sort_values("kind",key=lambda k:k.map(order)).itertuples())
        fut=[ex.submit(convert,r) for r in jobs]
        for i,(r,z) in enumerate(zip(jobs,fut),1):
            try:
                z.result()
            except Exception as e:
                erro.append(dict(file=r.file,error=repr(e)))
                print("ERROR",r.file,repr(e),flush=True)
            if i<=16 or i%10==0:
                print(i,len(jobs),r.file,r.device,r.kind,r.label,flush=True)
    pd.DataFrame(erro,columns=["file","error"]).to_csv(OUT/"errors.csv",index=False)


if __name__=="__main__":
    main()
