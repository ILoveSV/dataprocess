"""Distinguish comb-frequency drift from discontinuities at TDMS block joins."""

import csv
import json

import numpy as np
from nptdms import TdmsFile
from nptdms.reader import TdmsReader
from scipy import signal

from battery_comb_tracking import DEST as TRACKS, track
from plot_battery_three_channel_80s import FS, OUT, SOURCE
from shape_plots import plt

DEST = OUT / 'frequency_drift' / 'phase_break_audit'
CHANNELS = (1, 2, 3, 4, 5, 6, 7, 9, 10, 12)
PHASE_WIDTH = FS // 500


def raw_blocks(path):
    # Read each metadata update from the actual data file, not the sidecar index.
    boundaries, positions, stamped = [0], [], []
    with path.open('rb') as fp:
        reader = TdmsReader(fp)
        previous, pos = None, 0
        while pos < reader._data_file_size:
            seg, props = reader._read_segment_metadata(fp, pos, None, previous, False)
            reader._update_object_metadata(seg)
            objects = [o for o in seg.ordered_objects if o.has_data]
            if objects:
                n = objects[0].number_values
                assert len(objects) == 12 and all(o.number_values == n for o in objects)
                assert all(o.data_type.nptype == np.dtype('float64') for o in objects)
                assert seg.next_segment_pos - seg.data_position == 12 * n * 8 * seg.num_chunks
                if any('wf_start_time' in dict(p) for p in (props or {}).values()):
                    stamped.append(boundaries[-1])
                for k in range(seg.num_chunks):
                    positions.append(seg.data_position + k * 12 * n * 8)
                    boundaries.append(boundaries[-1] + n)
            previous, pos = seg, seg.next_segment_pos
            fp.seek(pos)
    return np.array(boundaries), positions, stamped


def block_period(x, f_hint):
    """Time-domain correlation over hundreds of cycles, with sub-sample lag refinement."""
    v = x - x.mean()
    width = len(v) // 4
    estimates = []
    for cycles in np.rint(f_hint * np.array([.033, .049, .062])).astype(int):
        lag = round(cycles * FS / f_hint)
        if lag + 9 + width > len(v):
            continue
        score = signal.correlate(v[lag-9:lag+9+width], v[:width], mode='valid', method='fft')
        k = int(score.argmax())
        if 0 < k < len(score) - 1:
            a, b, c = score[k-1:k+2]
            estimates.append(cycles * FS / (lag - 9 + k + .5 * (a-c)/(a-2*b+c)))
    return np.median(estimates) if estimates else np.nan


def demod(x, first, f, width):
    data = x.reshape(-1, width)
    t = (first + np.arange(len(x))).reshape(data.shape) / FS
    w = signal.windows.hann(width, sym=False)
    return (2 / w.sum()) * np.sum((data-data.mean(1, keepdims=True)) * w * np.exp(-2j*np.pi*f*t), 1)


def fit_comb(t, x, f, orders):
    phase = 2*np.pi*f * t[:, None] * orders
    design = np.column_stack((np.ones(len(t)), np.cos(phase), np.sin(phase)))
    p = np.linalg.lstsq(design, x, rcond=None)[0]
    return p[1:1+len(orders)] - 1j*p[1+len(orders):]


def phase_simulation(x, first, block_joins, f):
    t = (first + np.arange(len(x))) / FS
    ht = np.arange(1, 15)
    step_model = np.full_like(x,np.nan)
    continuous = None
    for lo, hi in zip(block_joins[:-1], block_joins[1:]):
        use = (t >= lo) & (t < hi)
        if not np.any(use):
            continue
        part = np.flatnonzero(use)
        if len(part) < FS//100:
            continue
        core = part[len(part)//3:2*len(part)//3]
        c = fit_comb(t[core], x[core], f, ht)
        if continuous is None:
            continuous = c
        phase = np.exp(2j*np.pi*f * t[part, None] * ht)
        step_model[part] = (phase @ (abs(continuous) * np.exp(1j*np.angle(c)))).real
    smooth = (np.exp(2j*np.pi*(f*t-.05*(t-t[0])**2)[:, None] * ht) @ continuous).real
    step_model[~np.isfinite(step_model)] = smooth[~np.isfinite(step_model)]
    return {key: track(y, round(f), [1])[:2]
            for key, y in [('raw', x), ('smooth', smooth), ('phase_break', step_model)]}


def locate_break(raw, frequencies, first, boundary):
    """Fit each side, then find the best phase break anywhere within +/-1 ms."""
    t = np.arange(-FS//100,FS//100) / FS
    lo = (t > -.009) & (t < -.002)
    hi = (t < .009) & (t > .002)
    near = abs(t) <= .001
    a, b = np.zeros((2,near.sum()))
    for x, f in zip(raw,frequencies):
        y = x[boundary-first-FS//100:boundary-first+FS//100]
        basis = 2*np.pi*f*t[:,None]*np.arange(1,24)
        design = np.column_stack((np.ones(len(t)),np.cos(basis),np.sin(basis)))
        errors = [s + (design[near] @ np.linalg.lstsq(design[k],y[k],rcond=None)[0] - y[near])**2 / y.var()
                  for s,k in [(a,lo),(b,hi)]]
        a,b = errors
    change = int(np.argmin(np.r_[0,np.cumsum(a-b)]))
    return change - int(np.sum(t[near] < 0)), float((a[:change].sum()+b[change:].sum()) / min(a.sum(),b.sum()))


def audit(path, tag, lo, hi):
    b, positions, stamps = raw_blocks(path)
    first, last = round(lo*FS), round(hi*FS)
    t = (first + (np.arange((last-first)//PHASE_WIDTH)+.5)*PHASE_WIDTH) / FS
    inside = np.flatnonzero((b[:-1] >= first) & (b[1:] <= last))
    cols, freqs, raw, hints = [], [], [], []
    with TdmsFile.open(path) as td:
        group, = td.groups()
        assert all(len(ch) == b[-1] for ch in group.channels())
        for ch in CHANNELS:
            with np.load(TRACKS / 'tracks' / f'{tag}_ch{ch:02d}.npz') as z:
                track_t, track_f = z['t'], z['f'][:,0]
                f = np.median(track_f[np.abs(track_t-lo) < .5])
            channel = group.channels()[ch-1]
            x = channel[first:last]
            raw.append(x)
            hints.append(f)
            cols.append(demod(x,first,f,PHASE_WIDTH))
            freqs.append([block_period(x[b[i]-first:b[i+1]-first],f) for i in inside])
            if ch == 5:
                cuts = b[(b > first) & (b < last)] / FS
                simulations = phase_simulation(x,first,np.r_[lo,cuts,hi],f)
                for i in inside:
                    n = b[i+1]-b[i]
                    for k in (0,n-128):
                        binary = np.fromfile(path,dtype='<f8',count=128,offset=positions[i]+8*(4*n+k))
                        np.testing.assert_array_equal(binary,x[b[i]-first+k:b[i]-first+k+128])
                if tag == '150341':
                    endpoint = []
                    for at in (1,79):
                        indexes = np.flatnonzero((b[:-1] >= (at-.5)*FS) & (b[1:] <= (at+.5)*FS))
                        hint = np.median(track_f[np.abs(track_t-at) < .5])
                        endpoint.append(float(np.nanmedian([block_period(channel[b[i]:b[i+1]],hint)
                                                            for i in indexes])))
                else:
                    endpoint = []
    z = np.column_stack(cols)
    ph_step = np.angle(z[1:]*z[:-1].conj(),deg=True)
    magnitude = np.median(abs(ph_step),axis=1)
    peaks, _ = signal.find_peaks(magnitude,height=12,distance=10)
    events = []
    for k in peaks:
        at = (t[k]+t[k+1])/2
        boundary = int(b[np.argmin(abs(b/FS-at))])
        near = boundary / FS
        offset, ratio = locate_break(raw,hints,first,boundary)
        events.append([at,near,(at-near)*1000,magnitude[k],offset,ratio])
    return dict(tag=tag, t=t, z=z, events=events, cuts=cuts, block_t=(b[inside]+b[inside+1])/(2*FS),
                block_f=np.array(freqs).T, sims=simulations, endpoint=endpoint, samples=int(b[-1]),
                stamp_block_count=len(stamps), block_count=len(b)-1, lo=lo, hi=hi)


def save_report(results):
    DEST.mkdir(parents=True,exist_ok=True)
    with (DEST/'boundary_events.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        w = csv.writer(fp)
        w.writerow(['file_tag','phase_change_s','nearest_raw_block_boundary_s','time_difference_ms',
                    'median_abs_phase_step_deg','waveform_break_offset_samples','sse_ratio_vs_no_break'])
        for r in results:
            w.writerows([[r['tag'],*e] for e in r['events']])
    with (DEST/'within_block_frequency.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        w = csv.writer(fp)
        w.writerow(['file_tag','block_center_s',*[f'ch{ch:02d}_hz' for ch in CHANNELS]])
        for r in results:
            w.writerows([[r['tag'],s,*f] for s,f in zip(r['block_t'],r['block_f'])])
    rows = []
    for r in results:
        info = {k:r[k] for k in ('tag','endpoint','samples','stamp_block_count','block_count')}
        info['n_phase_events'] = len(r['events'])
        info['max_phase_event_to_boundary_ms'] = max(abs(e[2]) for e in r['events'])
        info['sample_level_breaks_at_joins'] = sum(e[4] == 0 for e in r['events'])
        ch5 = r['block_f'][:,4]
        info['ch5_block_hz_min_max'] = [float(np.nanmin(ch5)),float(np.nanmax(ch5))]
        info['estimator_hz_min_max'] = {key:[float(freq[:,0].min()),float(freq[:,0].max())]
                                        for key,(_,freq) in r['sims'].items()}
        raw = r['sims']['raw'][1][:,0]
        rebuilt = r['sims']['phase_break'][1][:,0]
        info['phase_break_vs_raw_tracker_rmse_hz'] = float(np.sqrt(np.mean((raw-rebuilt)**2)))
        rows.append(info)
    (DEST/'summary.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
    print(json.dumps(rows,indent=2),flush=True)


def plot(r):
    plt.rcParams.update({'font.size':11,'axes.spines.top':False,'axes.spines.right':False})
    fig, axes = plt.subplots(3,1,figsize=(12.5,8.7),sharex=True,layout='constrained')
    for ax in axes:
        for cut in r['cuts']:
            ax.axvline(cut,color='.65',lw=.6,ls=':')
    for j,color in [(0,'#356282'),(4,'#ad3f37'),(6,'#377c57')]:
        ph = np.angle(r['z'][:,j]/r['z'][0,j],deg=True)
        axes[0].plot(r['t'],ph,'.',ms=2.4,color=color,label=f'CH{CHANNELS[j]}')
    axes[0].set(title='A  原始电压的相位：突跳贴着 TDMS 块边界（竖虚线）',ylabel='相位差（°）',ylim=(-190,190))
    axes[0].legend(ncol=3,frameon=False)
    raw_t,raw_f = r['sims']['raw']
    axes[1].plot(raw_t+r['lo'],raw_f[:,0],'o-',color='#ad3f37',label='原算法：0.2 s 可跨块')
    axes[1].plot(r['block_t'],r['block_f'][:,4],'o-',color='#356282',label='时域自相关：只用块内原始采样')
    axes[1].set(title='B  CH5：跨块结果出现尖跳，块内周期基本不变',ylabel='频率估计（Hz）')
    axes[1].legend(ncol=2,frameon=False)
    for key,color,label in [('phase_break','#ad3f37','块内频率固定，仅保留相位错位'),
                            ('smooth','#377c57','相位连续，只加缓慢频漂')]:
        t,f = r['sims'][key]
        axes[2].plot(t+r['lo'],f[:,0],'o-',color=color,label=label)
    axes[2].set(title='C  合成对照：两种输入都用原算法处理',ylabel='CH5 频率估计（Hz）',xlabel='文件内采集时间（s）')
    axes[2].legend(ncol=2,frameon=False)
    axes[2].set_xlim(r['lo'],r['hi'])
    for ax in axes[1:]:
        ax.ticklabel_format(useOffset=False,axis='y')
    fig.suptitle('11 月 20 日 TC2 独立空白 150341：基频尖跳的来源复核',fontsize=16)
    fig.savefig(DEST/'phase_break_vs_frequency.png',dpi=170)
    plt.close(fig)


def main():
    mixed, = SOURCE.parents[1].rglob('*151237*.tdms')
    results = [audit(SOURCE,'150341',42.8,44.2),audit(mixed,'151237',83.5,86.2)]
    save_report(results)
    plot(results[0])


if __name__ == '__main__':
    main()
