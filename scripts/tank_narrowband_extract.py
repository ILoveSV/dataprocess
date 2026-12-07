"""Full-record transparent tank spectra using the existing preflight and PSD accumulator."""
import json
import re
from pathlib import Path
import numpy as np
import pandas as pd
from nptdms import TdmsFile
from narrowband_transfer_extract import SpectrumAccumulator,ROOT,FS
from tdms_preflight import scan

RAW=Path('D:/Lab/raw/透明器件')
OUT=ROOT/'analysis/tank_narrowband_20261125'


def run():
    (OUT/'cache').mkdir(parents=True,exist_ok=True)
    inv=pd.read_csv(ROOT/'experiments/202611_tank_e/array_records.csv')
    records=[]
    for i,r in enumerate(inv.drop_duplicates('filename').itertuples(),1):
        path=RAW/r.path
        assert path.stat().st_size==r.bytes
        target=OUT/'cache'/Path(r.filename).with_suffix('.npz').name
        meta_path=target.with_suffix('.json')
        if not meta_path.exists():
            td=TdmsFile.read_metadata(path)
            g,=td.groups();channels=g.channels()
            assert len(channels)==12 and all(np.isclose(c.properties['wf_increment']*FS,1,rtol=1e-9) for c in channels)
            acc={c.path:SpectrumAccumulator(average=5) for c in channels}
            qc=list(scan(path,on_chunk=lambda key,x:acc[key].push(x)))
            assert all(q['integrity_ok'] and q['time_compatible'] for q in qc)
            arrays=list(acc.values())
            power=np.stack([a.spectra for a in arrays],axis=1)
            means=np.column_stack([a.means for a in arrays])
            var=np.column_stack([a.variances for a in arrays])
            np.savez_compressed(target,psd=power,mean=means,variance=var)
            kv=re.search(r'/(\d+)kv(?:/|$)',r.group,re.I)
            detector='TC1' if '1855C19' in r.ni_first else 'TC2'
            meta=dict(file=r.filename,path=r.path,source=str(path),bytes=r.bytes,group=r.group,
                      detector=detector,kv=int(kv[1]) if kv else 0,
                      medium='salt' if '盐' in r.group else 'fresh' if '信号源' in r.group else 'control',
                      duration=r.duration_s,channels=r.channels,clusters=r.clusters,
                      pulse_score=r.pulse_score,qc=qc,cache=str(target),start=r.wf_start_time)
            meta_path.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
        meta=json.loads(meta_path.read_text('utf-8'))
        records.append({k:v for k,v in meta.items() if k!='qc'})
        pd.DataFrame(records).to_csv(OUT/'records.csv',index=False,encoding='utf-8-sig')
        print(i,len(inv.drop_duplicates('filename')),r.filename,meta['detector'],meta['kv'],flush=True)


if __name__=='__main__':run()
