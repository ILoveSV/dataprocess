"""Build harmonics and full-band power on a common background-only estimator."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile

from investigate_highband_drift import BATTERY, COMMON, FS, INV, ROOT, SJQ, TANK, anchors, frequency
from narrowband_transfer_extract import SpectrumAccumulator
from tdms_preflight import scan

OUT = ROOT/"analysis/background_state_full_spectrum_20261126"
EDGES = np.array([0,100,1000,5000,10000,20000,40000,60000,80000,100000,120000,
                  140000,160000,180000,200000])
BANDS = [f"b{a}_{b}" for a,b in zip(EDGES[:-1], EDGES[1:])]
H_ORDERS = np.arange(1,22)
H_GROUPS = dict(h1=(1,1),h2_5=(2,5),h6_10=(6,10),h11_16=(11,16),h17_21=(17,21))
TANK_CH = {"TC1":(2,3,5,6,7,9,10), "TC2":(3,5,6,7,9,10,12)}


def band_power(power, edges, df):
    limits = (edges//df).astype(int)
    assert np.all(limits*df == edges)
    return np.add.reduceat(power,limits[:-1],axis=-1,dtype="float64")


def compact(psd, means, variances, known, ch, df):
    """Input PSD is V²/Hz. Partition the one-sided spectrum without double counting."""
    out = []
    for j,c in enumerate(ch):
        p = psd[:,j]*df
        f = frequency(p,known[c],df)
        band = band_power(p, EDGES, df)
        fine = band_power(p,np.arange(0,200001,1000),df)
        assert np.allclose(band.sum(1),fine.sum(1),rtol=1e-7,atol=1e-18)
        ix = np.rint(f[:,None]*H_ORDERS/df).astype(int)
        assert (ix+round(50/df)).max() < p.shape[1]
        b = ix[:,:,None]+np.arange(-round(50/df),round(50/df)+1)
        hp = p[np.arange(len(p))[:,None,None],b].sum(2,dtype="float64")
        hgroups = [hp[:,lo-1:hi].sum(1) for lo,hi in H_GROUPS.values()]
        ac = variances[:,j]
        row = np.column_stack([f,means[:,j],ac,band,*hgroups])
        out.append((row,fine,hp))
    return tuple(np.stack(x,axis=1) for x in zip(*out))


def from_raw(source, ch, known):
    path = OUT/"cache"/(source.stem+".npz")
    size = source.stat().st_size
    if path.exists():
        with np.load(path) as z:
            assert z["bytes"]==size and np.array_equal(z["ch"],ch)
            return z["x"],z["fine"],z["orders"]
    td = TdmsFile.read_metadata(source)
    grp, = td.groups()
    chan = grp.channels()
    assert len(chan)==12 and all(np.isclose(c.properties["wf_increment"]*FS,1) for c in chan)
    accum = {chan[c-1].path: SpectrumAccumulator(average=5) for c in ch}
    qc = list(scan(source,on_chunk=lambda k,x:accum[k].push(x) if k in accum else None))
    assert all(q["integrity_ok"] and q["time_compatible"] for q in qc)
    p = np.stack([a.spectra for a in accum.values()],axis=1)
    n = len(p)*5
    m = np.stack([a.means[:n] for a in accum.values()],axis=1).reshape(-1,5,len(ch))
    v = np.stack([a.variances[:n] for a in accum.values()],axis=1).reshape(m.shape)
    x,fine,orders = compact(p,m.mean(1),v.mean(1)+m.var(1),known,ch,10)
    np.savez_compressed(path,bytes=size,ch=ch,x=x,fine=fine,orders=orders)
    return x,fine,orders


def from_tank(path, ch, known):
    with np.load(path) as z:
        idx=np.asarray(ch)-1
        p=z["psd"][:,idx]
        m=z["mean"][:len(p)*5,idx].reshape(-1,5,len(ch))
        v=z["variance"][:len(p)*5,idx].reshape(m.shape)
    return compact(p,m.mean(1),v.mean(1)+m.var(1),known,ch,10)


def raw_records(inv):
    for dist in (2,3,4):
        meta=json.loads((ROOT/f"experiments/20261112_pump/cache/back{dist}/metadata.json").read_text("utf-8"))
        path=Path(meta["source"])
        assert path.stat().st_size==meta["bytes"]
        yield path, "TC2", "pump_STOP", COMMON, anchors(inv,path.name[:14])
    for path in sorted(BATTERY.glob("*.tdms")):
        yield path, "TC2", "battery_BG", COMMON, anchors(inv,path.name[:14])
    table=pd.read_csv(SJQ/"channels.csv")
    for file in pd.read_csv(SJQ/"files.csv").sort_values("start_utc").file.head(2):
        path,=Path("D:/Lab/raw/sjq").rglob(file)
        known=table[table.file.eq(file)].set_index("ch").f0_hz.to_dict()
        yield path, "TC1", "sjq_BG", COMMON, known


def gather():
    inv=pd.read_csv(INV)
    for path,device,family,ch,known in raw_records(inv):
        x,fine,orders=from_raw(path,ch,known)
        yield dict(case=path.stem,device=device,family=family,day=path.stem[:8],group=path.stem,
                   time=path.stem,tstep=.5,ch=ch,x=x,fine=fine,orders=orders)
    tank_check=pd.read_csv(ROOT/"analysis/highband_drift_root_cause_20261126/tank_controls.csv")
    tank=pd.read_csv(TANK)
    for r in tank[tank.medium.eq("control") & tank.file.isin(tank_check.case)].itertuples():
        ch=TANK_CH[r.detector]
        known=anchors(inv,r.file[:14])
        assert set(ch).issubset(set(map(int,r.channels.split(";"))) & known.keys())
        x,fine,orders=from_tank(r.cache,ch,known)
        yield dict(case=r.file,device=r.detector,family="tank_BG",day=r.start[:10].replace("-",""),
                   group=r.group,time=r.start,tstep=.5,ch=ch,x=x,fine=fine,orders=orders)


if __name__=="__main__":
    (OUT/"cache").mkdir(parents=True,exist_ok=True)
    inv=pd.read_csv(INV)
    for path, device, family, ch, known in raw_records(inv):
        x,_,_=from_raw(path,ch,known)
        print(path.stem,device,family,len(x),flush=True)
