"""Independent one-second raw Welch check of the discovered shared 42 kHz line."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import signal

from battery_20261120_extract import FS, OUT
from battery_20261120_stack import DEST as STACK
from battery_comb_report import timing
from battery_reference_spectra import DEST


def main():
    inv=json.loads((OUT/"inventory.json").read_text("utf-8"))
    edges=pd.read_csv(STACK/"edges.csv",dtype={"tag":str})
    cycles=pd.read_csv(STACK/"cycles.csv",dtype={"tag":str})
    records=[]
    (DEST/"validation_cache").mkdir(exist_ok=True)
    for row in inv:
        tag=row["tag"]
        with np.load(DEST/"spectral_cache"/f"{tag}.npz") as z:
            path=Path(str(z["source"]))
        specs,_,_=timing(row,edges,cycles)
        picked={}
        for a,b,region in specs:
            if region not in picked and b-a>=1.2:
                picked[region]=(a+b-1)/2
        with TdmsFile.open(path) as td:
            g,=td.groups()
            for region,start in picked.items():
                ps=[]
                for ch,c in enumerate(g.channels(),1):
                    x=c[round(start*FS):round(start*FS)+FS]
                    f,p=signal.welch(x,fs=FS,nperseg=FS//2,noverlap=FS//4,detrend="constant",window="hann")
                    ix=(f>=42200)&(f<=42260)
                    ps.append(p[ix])
                    records.append(dict(tag=tag,region=region,ch=ch,start_s=start,duration_s=1,
                                        rms_uv=np.sqrt(p[ix].sum()*2)*1e6,peak_hz=f[ix][np.argmax(p[ix])]))
                np.savez_compressed(DEST/"validation_cache"/f"{tag}_{region}.npz",f=f[ix],psd=np.array(ps))
        print(f"{tag}: independent raw snippets checked",flush=True)
    pd.DataFrame(records).to_csv(DEST/"independent_raw_validation.csv",index=False,encoding="utf-8-sig")


if __name__=="__main__":
    main()
