"""Check TC1 single-channel peaks against matched-window historical blanks."""
from pathlib import Path

import numpy as np
import pandas as pd

from analyze_202611_tank_e import smu_trace

PROJECT=Path(__file__).resolve().parents[1]
EXP=PROJECT/"experiments/202611_tank_e"
OUT=EXP/"single_channel_review"
RAW=Path("D:/Lab/raw/水下信号探测/水桶单通道测试数据")
EMPTY="空桶"
SALT="盐水+信号源"
FRESH="注水+信号源"
NORTH="正北方向"
NW="西北方向"


def scores(path,end):
    t,x,_=smu_trace(path)
    t=t-t[0]
    if t[-1]<end:
        raise ValueError(f"Record shorter than the comparison interval: {path}")
    bg=x[t<1]
    x=x-np.median(bg)
    sigma=1.4826*np.median(abs(bg-np.median(bg)))
    use=(t>=1)&(t<end)
    at=t[use]
    a=x[use]
    bins=np.floor(5*(at-1)).astype(int)
    blocks=[np.median(a[bins==k]) for k in np.unique(bins) if (bins==k).sum()>=5]
    if not len(blocks):
        raise ValueError(f"No supported 0.2 s bins: {path}")
    return dict(negative_na=-a.min(),positive_na=a.max(),robust_sd_na=sigma,
                peak_in_baseline_sd=-a.min()/sigma if sigma>0 else np.nan,
                negative_block_na=-min(blocks),observed_blocks=len(blocks),window_end_s=end)


def main():
    records=pd.read_csv(OUT/"smu_records.csv")
    guards={}
    for state,direction,end in [(SALT,NORTH,10),(FRESH,NW,5)]:
        group=f"{EMPTY}/{direction}"
        d=records[records.group==group]
        if len(d)!=5:
            raise ValueError(f"Expected five historical blanks: {group}")
        b=pd.DataFrame([scores(RAW/path,end) for path in d.path])
        guards[state]=(group,end,b)
    results,bases=[],[]
    for state,(group,end,b) in guards.items():
        data=records[records.group.str.startswith(state+"/")]
        level=b.negative_na.max()
        block_level=b.negative_block_na.max()
        bases.append(dict(state=state,blank_group=group,n=len(b),end_s=end,
                         median_blank_peak_na=b.negative_na.median(),max_blank_peak_na=level,
                         max_blank_block_na=block_level))
        for row in data.itertuples(index=False):
            q=scores(RAW/row.path,end)
            results.append(dict(path=row.path,group=row.group,kv=row.nominal_kv,**q,
                                negative_dominates=q["negative_na"]>q["positive_na"],
                                greater_than_3mad=q["peak_in_baseline_sd"]>3,
                                greater_than_blank_max=q["negative_na"]>level,
                                block_greater_than_blank_max=q["negative_block_na"]>block_level))
    f=pd.DataFrame(results)
    f.to_csv(OUT/"tc1_checks_per_record.csv",index=False,encoding="utf-8-sig")
    s=f.groupby(["group","kv"]).agg(
        n=("path","size"),median_peak_na=("negative_na","median"),
        negative_dominates=("negative_dominates","sum"),above_3mad=("greater_than_3mad","sum"),
        above_blank=("greater_than_blank_max","sum"),above_blank_200ms=("block_greater_than_blank_max","sum"))
    s.to_csv(OUT/"tc1_checks_by_group.csv",encoding="utf-8-sig")
    pd.DataFrame(bases).to_csv(OUT/"tc1_historical_blank_limits.csv",index=False,encoding="utf-8-sig")
    print(s.round(3).to_string())
    print(pd.DataFrame(bases).round(3).to_string(index=False))


if __name__=="__main__":
    main()
