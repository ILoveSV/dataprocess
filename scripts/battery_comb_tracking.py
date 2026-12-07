"""Track intrinsic battery-channel combs from raw samples without filtering."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft, signal

from battery_20261120_stack import OUT, PRIMARY, DEST as STACK
from battery_spectral_survey import DEST as SPECTRAL, FS

DEST = OUT / "comb_tracking"
HALF = FS // 10
DT = 2 * HALF / FS
DF = FS / HALF
WIDTH = 7


def catalog():
    table = pd.read_csv(SPECTRAL/"power_structure.csv")
    result = {}
    for i in PRIMARY + 1:
        rows = table[(table.ch==i)&table.key.isin(["150341_bg","150823_bg"])]
        anchor = float(rows.iloc[0].reference_ridge_hz)
        harmonics = np.arange(1, int((FS/2-250)/anchor)+1)
        strength = []
        for r in rows.itertuples():
            with np.load(SPECTRAL/"cache"/r.key/f"ch{i:02d}.npz") as z:
                p = z["psd"]
                strength.append([p[round(h*r.reference_ridge_hz)-4:round(h*r.reference_ridge_hz)+5].max()
                                 for h in harmonics])
        best = np.argsort(np.mean(strength,axis=0))[-WIDTH:]
        selected = sorted(set(harmonics[best]) | {1})
        result[str(i)] = dict(anchor_hz=anchor,harmonics=[int(h) for h in selected])
    return result


def interpolate(power,k):
    rows=np.arange(len(k))
    a,b,c=(np.log(np.maximum(power[rows,k+j],1e-300)) for j in (-1,0,1))
    denom=a-2*b+c
    return k+np.divide(.5*(a-c),denom,out=np.zeros_like(a),where=denom!=0).clip(-.5,.5)


def measure(spec, bins, power):
    """Two Hann projections: phase advance refines the local peak's frequency."""
    j=np.arange(len(bins))
    z=spec[j,:,bins]
    coarse=interpolate(power,bins)
    off=np.angle(z[:,1]*z[:,0].conj())/(2*np.pi)
    fbin=bins+off+np.rint(coarse-bins-off)
    delta=fbin-bins
    response=np.ones(len(bins))
    safe=np.abs(1-delta**2)>1e-9
    response[safe]=np.sinc(delta[safe])/(1-delta[safe]**2)
    response[~safe]=.5
    centered=z*((-1.)**bins)[:,None]
    rotate=np.exp(1j*np.pi*fbin)
    phasor=(centered[:,0]*rotate+centered[:,1]*rotate.conj())/2/response
    return fbin*DF,phasor


def track(x, anchor, harmonics):
    length=len(x)//(2*HALF)
    windows=x[:length*2*HALF].reshape(length,2,HALF)
    hann=signal.windows.hann(HALF,sym=False)
    all_f,all_phase=[],[]
    for segment in np.array_split(windows,max(1,(length+23)//24)):
        spec=fft.rfft((segment-segment.mean(axis=-1,keepdims=True))*hann,axis=-1,workers=2)*(2/hann.sum())
        power=(abs(spec)**2).sum(axis=1)
        a,b=round((anchor-130)/DF),round((anchor+35)/DF)
        k=power[:,a:b+1].argmax(axis=1)+a
        fundamental,base=measure(spec,k,power)
        f=[fundamental]; ph=[abs(base).astype(complex)]
        phase=np.angle(base)
        for h in harmonics[1:]:
            nominal=np.rint(h*fundamental/DF).astype(int)
            offsets=np.arange(-2,3)
            choices=np.clip(nominal[:,None]+offsets,1,power.shape[1]-2)
            ks=choices[np.arange(len(k)),power[np.arange(len(k))[:,None],choices].argmax(1)]
            fh,c=measure(spec,ks,power)
            f.append(fh)
            ph.append(c*np.exp(-1j*h*phase))
        all_f.append(np.column_stack(f))
        all_phase.append(np.column_stack(ph))
    return (np.arange(length)+.5)*DT,np.vstack(all_f),np.vstack(all_phase)


def extract():
    inventory=json.loads((OUT/"inventory.json").read_text("utf-8"))
    qc=json.loads((OUT/"ch8_rms_stack"/"preflight.json").read_text("utf-8"))
    checked={r["tag"]:r["qc"] for r in qc}
    cat=catalog()
    (DEST/"catalog.json").write_text(json.dumps(cat,indent=2),encoding="utf-8")
    for r in inventory:
        tag=r["tag"]
        q=checked[tag]
        if not all(v["integrity_ok"] and v["time_compatible"] for v in q):
            raise ValueError(f"Invalid TDMS: {tag}")
        with TdmsFile.open(Path(r["source"])) as td:
            group,=td.groups()
            channels=group.channels()
            if len(channels)!=12 or any(len(c)!=v["samples"] or
                                        not np.isclose(c.properties["wf_increment"]*FS,1,rtol=1e-9,atol=0)
                                        for c,v in zip(channels,q)):
                raise ValueError(f"Changed channel metadata: {tag}")
            for ch in PRIMARY+1:
                target=DEST/"tracks"/f"{tag}_ch{ch:02d}.npz"
                if target.exists():
                    continue
                mode=cat[str(ch)]
                x=channels[ch-1][:]
                t,f,c=track(x,mode["anchor_hz"],mode["harmonics"])
                np.savez_compressed(target,t=t,f=f,c=c,h=mode["harmonics"])
                del x
        print(f"{tag}: {len(cat)} combs tracked",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-only",action="store_true")
    args=parser.parse_args()
    (DEST/"tracks").mkdir(parents=True,exist_ok=True)
    if not args.report_only:
        extract()
    from battery_comb_report import report
    report()


if __name__=="__main__":
    main()
