"""Read-only raw SJQ audit, independent of the external comb subtraction."""
from pathlib import Path
import re

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from nptdms import TdmsFile
from scipy import fft, signal

from background_period_report import comb, peaks
from tdms_preflight import scan

ROOT = Path(__file__).resolve().parents[1]
RAW = Path('D:/Lab/raw/sjq')
OUT = ROOT / 'analysis/sjq_signal_audit_20261125'
FS = 400_000
N = 40_000
WIN = signal.windows.hann(N, sym=False)
F = fft.rfftfreq(N, 1/FS)
BANDS = [(20,100), (100,1000), (1000,20_000), (20_000,80_000), (80_000,200_000)]


def refine(power, idx):
    a,b,c = np.log(np.maximum(power[idx+np.array([-1,0,1])],1e-30))
    den = a-2*b+c
    return (idx + (np.clip(.5*(a-c)/den,-.5,.5) if den else 0))*10


class Blocks:
    def __init__(self):
        self.tail = np.empty(0)
        self.stats = []
        self.fold = []
        self.phase = []
        self.diff = []
        self.low = []
        self.anchor = None
        self.last = None

    def push(self, part):
        x = np.concatenate((self.tail,part))
        end = len(x)//N*N
        self.tail = x[end:].copy()
        for row in x[:end].reshape(-1,N):
            dc = row.mean()
            v = row-dc
            spec = np.abs(fft.rfft(v*WIN))**2
            if self.anchor is None:
                found = comb(peaks(spec,10))
                if found is None:
                    raise ValueError('Could not confirm a harmonic comb')
                self.anchor = found[1]
            k = round(self.anchor/10)
            k = k-8+np.argmax(spec[k-8:k+9])
            hz = refine(spec,k)
            k4 = 397+np.argmax(spec[397:404])
            lowk = 5+np.argmax(spec[5:400]); self.low.append((refine(spec,lowk),spec[lowk]))
            # RMS for the strongest local tone; distinguish this from pulse peak-to-peak.
            tone = 2**.5*np.sqrt(spec[k4])/WIN.sum()
            band = [np.sqrt(2*spec[(F>=a)&(F<b)].sum()/(N*(WIN@WIN))) for a,b in BANDS]
            self.stats.append((dc,v.std(),hz,refine(spec,k4),tone,*band))
            self.fold.append(v.reshape(-1,100).mean(axis=0))
            ph = (v.reshape(-1,400)@np.exp(-2j*np.pi*self.anchor*np.arange(400)/FS))
            self.phase.append(ph)
            dx = np.diff(row,prepend=row[0] if self.last is None else self.last).reshape(-1,400)
            idx = np.argmax(abs(dx),axis=1)
            self.diff.append(np.column_stack((np.max(abs(dx),axis=1),idx)))
            self.last=row[-1]


def audit(path):
    meta=TdmsFile.read_metadata(path)
    group,=meta.groups()
    channels=group.channels()
    names=[c.properties['NI_ChannelName'] for c in channels]
    if len(names)!=12 or not all(np.isclose(c.properties['wf_increment']*FS,1) for c in channels):
        raise ValueError(f'Unexpected channel layout or rate: {path}')
    acc={c.path:Blocks() for c in channels}
    qc=list(scan(path,on_chunk=lambda key,x:acc[key].push(x)))
    if not all(q['integrity_ok'] and q['time_compatible'] for q in qc):
        raise ValueError(f'Preflight failed: {path}')
    a=list(acc.values())
    metrics=np.stack([v.stats for v in a],axis=1)
    fold=np.stack([v.fold for v in a],axis=1)
    ph=np.column_stack([np.concatenate(v.phase) for v in a])
    dif=np.stack([np.concatenate(v.diff) for v in a],axis=1)
    low=np.stack([v.low for v in a],axis=1)
    base=np.array([v.anchor for v in a]);hz=np.repeat(metrics[:,:,2],100,axis=0)
    expect=2*np.pi*(hz[:-1]+hz[1:])*.0005
    angle=np.angle(ph[1:]*ph[:-1].conj()*np.exp(-1j*expect))
    valid=np.minimum(abs(ph[:-1]),abs(ph[1:]))>.15*np.median(abs(ph),axis=0)
    phase_count=np.sum((abs(angle)>.55)&valid,axis=1)
    ix=np.flatnonzero(phase_count>=5)
    groups=np.split(ix,np.flatnonzero(np.diff(ix)>3)+1)
    phase_events=[(int(i[np.argmax(phase_count[i])])+1,int(phase_count[i].max())) for i in groups if len(i)]
    # Near-coincident strongest raw differences; conservative diagnostic, not a discharge classifier.
    same=np.array([np.convolve(np.bincount(row[:,1].astype(int),weights=(row[:,0]>.1),minlength=400),
                               np.ones(3),mode='same').max() for row in dif])
    event_ix=np.flatnonzero(same>=3)
    records=[]
    for j,name in enumerate(names):
        m=metrics[:,j]
        p2p=np.ptp(fold[:,j],axis=1)
        records.append(dict(file=path.name,condition=path.parent.name,channel=name,ch=j+1,
            anchor_hz=base[j],f0_hz=np.median(m[:,2]),f0_p05_hz=np.quantile(m[:,2],.05),
            f0_p95_hz=np.quantile(m[:,2],.95),dc_v=np.median(m[:,0]),rms_mv=np.median(m[:,1])*1e3,
            rms4k_uv=np.median(m[:,4])*1e6,peak4k_hz=np.median(m[:,3]),
            fold4k_pp_uv=np.median(p2p)*1e6,adjacent_diff_max_mv=dif[:,j,0].max()*1e3,
            n_diff_over_100mv=int((dif[:,j,0]>.1).sum()),
            **{f'band_{l}_{h}_uv':np.median(m[:,5+k])*1e6 for k,(l,h) in enumerate(BANDS)}))
    np.savez(OUT/(path.stem+'.npz'),metrics=metrics,fold=fold,phase=ph,phase_count=phase_count,
             phase_events=np.asarray(phase_events).reshape(-1,2),diff=dif,coincident_ms=event_ix,low=low)
    return records,qc,dict(file=path.name,condition=path.parent.name,seconds=len(channels[0])/FS,
        blocks=len(metrics),phase_events=len(phase_events),raw_coincident_ms=len(event_ix),
        start_utc=str(channels[0].properties['wf_start_time']))


def report(rows,files):
    rows.to_csv(OUT/'channels.csv',index=False,encoding='utf-8-sig')
    ref=rows[rows.file==files.file.iloc[0]].set_index('ch')
    for i,file in enumerate(files.file):
        c=rows[rows.file==file].set_index('ch')
        delta=(c.f0_hz/ref.f0_hz-1)*100
        files.loc[i,'common_drift_pct']=delta.median()
        files.loc[i,'channel_drift_min_pct']=delta.min()
        files.loc[i,'channel_drift_max_pct']=delta.max()
        files.loc[i,'median_dc_change_mv']=((c.dc_v-ref.dc_v)*1e3).median()
        for ch in (5,):
            files.loc[i,'mod2_ai0_tone_uv']=c.loc[ch,'rms4k_uv']
            files.loc[i,'other_tone_median_uv']=c.drop(ch).rms4k_uv.median()
        files.loc[i,'overall_max_diff_mv']=c.adjacent_diff_max_mv.max()
    files.to_csv(OUT/'files.csv',index=False,encoding='utf-8-sig')
    clock=pd.to_datetime(files.start_utc,format='mixed')
    start=(clock-clock.iloc[0]).dt.total_seconds().to_numpy()
    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False})
    fig,axes=plt.subplots(3,1,figsize=(13,8),sharex=True,layout='constrained')
    for i,r in enumerate(files.itertuples()):
        with np.load(OUT/(Path(r.file).stem+'.npz')) as z:
            m=z['metrics'];t=start[i]+.05+.1*np.arange(len(m))
        axes[0].plot(t,100*(m[:,:,2]/ref.f0_hz.to_numpy()-1),lw=.6,alpha=.55)
        axes[1].plot(t,1e3*np.median(m[:,:,0]-ref.dc_v.to_numpy(),axis=1),color='#226970')
        axes[2].plot(t,m[:,4,4]*1e6,color='#b55835',label='Mod2/ai0' if i==0 else None)
        axes[2].plot(t,np.median(np.delete(m[:,:,4],4,axis=1),axis=1)*1e6,color='#32778a',
                     label='其他通道中位数' if i==0 else None)
        for ax in axes:ax.axvspan(t[0],t[-1],color='0.75',alpha=.13)
    axes[0].set(ylabel='基频相对首份背景 (%)');axes[1].set(ylabel='工作点变化 (mV)')
    axes[2].set(ylabel='约4 kHz局部峰 RMS (µV)',yscale='log',xlabel='相对首份记录的真实采集时间 (s)')
    axes[2].legend();axes[0].set_xticks(start+files.seconds/2,files.condition,rotation=0)
    axes[2].set_xlabel('按真实采集时间排布；空白为未采集间隔')
    fig.savefig(OUT/'timeline.png',dpi=145);plt.close(fig)
    print(files.to_string(index=False))


def main():
    OUT.mkdir(exist_ok=True)
    rows,qc,files=[],[],[]
    for p in sorted(RAW.rglob('*.tdms'),key=lambda p:p.name):
        a,b,c=audit(p);rows.extend(a);qc.extend(b);files.append(c)
        print(p.parent.name,p.name,'done',flush=True)
    pd.DataFrame(qc).to_csv(OUT/'preflight.csv',index=False,encoding='utf-8-sig')
    report(pd.DataFrame(rows),pd.DataFrame(files))


if __name__=='__main__':main()
