"""CH8-referenced low-kV audit using existing full-rate tank caches.

Exploratory repeated-file checks, not independent switch truth or a blind test.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import ndimage
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from tank_narrowband_extract import OUT as PRE
from tank_tc2_reference import coefficient

OUT = PRE.parent / 'tank_tc2_lowkv_audit_20261127'
WIDTHS = (7, 31, 101)
CENTERS = np.arange(50, 199000, 10)
INDICES = CENTERS // 10


def reference(m):
    d = np.diff(ndimage.median_filter(m, size=3))
    a = 10 + np.argmin(d[10:80])
    b = a + 30 + np.argmax(d[a + 30:])
    return (a + 1)*.1, (b + 1)*.1, d[a], d[b]


def masks(t, on, off):
    return (t < on-.5), ((t >= on+.5) & (t < off-.5)), (t >= off+.5)


def levels(t, x, on, off):
    return np.array([np.median(x[u], axis=0) if u.any() else np.full(x.shape[1:], np.nan)
                     for u in masks(t, on, off)])


def power(p, width):
    return ndimage.uniform_filter1d(p, width, axis=-1, mode='nearest')[..., INDICES]*(width*10)


def coefficients(p, on, off):
    return np.stack([coefficient(10*np.log10(np.maximum(power(p, w), 1e-30)), on, off)
                     for w in WIDTHS])


def fit_weights(n, on, off):
    # Same nuisance projection as tank_tc2_reference.coefficient.
    t = np.arange(n)*.5+.25
    use = (t >= 1) & (t < min(15, t[-1])) & (abs(t-on) > .5) & (abs(t-off) > .5)
    a = np.column_stack([np.ones(use.sum()), t[use]-t[use].mean()])
    q = ((t[use] >= on) & (t[use] < off)).astype(float)
    q -= a@np.linalg.lstsq(a, q, rcond=None)[0]
    out = np.zeros(n)
    if q@q < .1:
        return np.full(n, np.nan)
    out[use] = q/(q@q)
    return out


def background_limit(values):
    a = np.asarray(values)
    available = np.isfinite(a).any(axis=0)
    maximum = np.max(np.where(np.isfinite(a), a, -np.inf), axis=0)
    return np.where(available, np.maximum(maximum, .1), np.inf)


def main():
    OUT.mkdir(exist_ok=True)
    inv = pd.read_csv(PRE/'split_manifest.csv')
    tc = inv[(inv.detector == 'TC2') & ((inv.kv.isin([5, 10])) | (inv.medium == 'control'))].copy()
    tc['shield'] = tc.group.str.contains('屏蔽')
    targets = tc[tc.kv > 0]
    ordinary = targets[~targets.shield]
    control = tc[tc.medium == 'control']
    effects, refs, moments = {}, [], {}
    for r in tc.itertuples():
        with np.load(r.cache) as z:
            m, v = z['mean'], z['variance']
        on, off, down, up = reference(m[:, 7])
        t = np.arange(len(m))*.1+.05
        lev = levels(t, m[:, 7], on, off)
        refs.append(dict(file=r.file, medium=r.medium, kv=r.kv, shield=r.shield,
                         split=r.split, down_s=on, up_s=off, down_step_mv=down*1e3,
                         up_step_mv=up*1e3, pre_v=lev[0], middle_v=lev[1], post_v=lev[2],
                         middle_minus_pre_mv=(lev[1]-lev[0])*1e3,
                         pre_first_second_v=np.median(m[:10, 7]),
                         max_min_v=np.ptp(m[:, 7])))
        moments[r.file] = (t, m, v)
        if r.kv:
            with np.load(r.cache) as z:
                effects[r.file] = coefficients(z['psd'], on, off)
    ref = pd.DataFrame(refs).set_index('file', drop=False)
    ref.to_csv(OUT/'ch8_reference.csv', index=False, encoding='utf-8-sig')
    groups = {(med, kv): g for (med, kv), g in ordinary.groupby(['medium', 'kv'])}
    templates = {key: [(ref.loc[f, 'down_s'], ref.loc[f, 'up_s'])
                       for f in g[g.split == 'discovery'].file] for key, g in groups.items()}
    null = {key: {} for key in groups}
    for i, r in enumerate(control.itertuples(), 1):
        with np.load(r.cache) as z:
            p = z['psd']
        weights = {key: np.array([fit_weights(len(p), a, b) for a, b in times])
                   for key, times in templates.items()}
        arrays = {key: [] for key in groups}
        for w in WIDTHS:
            db = 10*np.log10(np.maximum(power(p, w), 1e-30))
            for key in groups:
                values = np.einsum('kt,tcf->kcf', weights[key], db, optimize=True)
                arrays[key].append(np.nanmax(abs(values), axis=0))
        for key in groups:
            null[key][r.file] = np.stack(arrays[key])
            good = set(map(int, r.channels.split(';')))
            for ch in range(1, 13):
                if ch not in good:
                    null[key][r.file][:, ch-1, :] = np.nan
        print('control', i, len(control), r.file, flush=True)
    choices, results, details = [], [], []
    for (med, kv), g in groups.items():
        train = g[g.split == 'discovery']
        b = np.stack([effects[f] for f in train.file])
        medb = np.median(b, axis=0)
        threshold = background_limit([null[(med, kv)][f]
                                      for f in control[control.split == 'discovery'].file])
        score = abs(medb)/threshold * np.mean(np.sign(b) == np.sign(medb), axis=0)**4
        good = set(range(1, 13)) - {8}
        for r in train.itertuples():
            good &= set(map(int, r.channels.split(';')))
        # Avoid integrating over DC or the top of the sampled spectrum.
        for wi, w in enumerate(WIDTHS):
            score[wi, :, CENTERS <= max(500, w*5)] = 0
        for ch in sorted(good):
            wi, k = np.unravel_index(np.argmax(score[:, ch-1]), score[:, ch-1].shape)
            direction = np.sign(medb[wi, ch-1, k])
            spec = dict(medium=med, kv=kv, ch=ch, center_hz=int(CENTERS[k]), bins=WIDTHS[wi],
                        width_hz=WIDTHS[wi]*10, direction=direction,
                        training_effect_db=medb[wi, ch-1, k], threshold_db=threshold[wi, ch-1, k],
                        discovery_score=score[wi, ch-1, k])
            choices.append(spec)
            evaluate = tc[((tc.medium == med) & (tc.kv == kv)) | (tc.medium == 'control')]
            for r in evaluate.itertuples():
                is_null = r.medium == 'control'
                if ch not in set(map(int, r.channels.split(';'))):
                    continue
                val = null[(med, kv)][r.file][wi, ch-1, k] if is_null else effects[r.file][wi, ch-1, k]
                hit = (val if is_null else direction*val) > spec['threshold_db']
                role = 'control_'+r.split if is_null else 'shield' if r.shield else r.split
                results.append(dict(**spec, file=r.file, role=role, effect_db=val, exceeds=bool(hit)))
            for r in g.itertuples():
                with np.load(r.cache) as z:
                    p = z['psd'][:, ch-1]
                t = np.arange(len(p))*.5+.25
                ci = spec['center_hz']//10
                a, btime = ref.loc[r.file, ['down_s', 'up_s']]
                rms = np.sqrt(p[:, ci-WIDTHS[wi]//2:ci+WIDTHS[wi]//2+1].sum(1)*10)*1e6
                le = levels(t, rms, a, btime)
                details.append(dict(**spec, file=r.file, split=r.split, before_uv=le[0],
                                    during_uv=le[1], after_uv=le[2],
                                    up_vs_before_db=20*np.log10(le[1]/le[0]),
                                    up_vs_after_db=20*np.log10(le[1]/le[2])))
    choices = pd.DataFrame(choices)
    result = pd.DataFrame(results)
    detail = pd.DataFrame(details)
    for name, frame in [('candidates', choices), ('evaluation', result), ('levels', detail)]:
        frame.to_csv(OUT/(name+'.csv'), index=False, encoding='utf-8-sig')
    summary = result.groupby(['medium', 'kv', 'ch', 'center_hz', 'width_hz', 'role']).agg(
        n=('exceeds', 'size'), hits=('exceeds', 'sum'), median_effect_db=('effect_db', 'median')).reset_index()
    summary.to_csv(OUT/'summary.csv', index=False, encoding='utf-8-sig')
    make_plots(ordinary, ref, moments, choices)
    configuration = dict(source_manifest=str(PRE/'split_manifest.csv'), ch8_reference='existing down/up rule',
                         widths_bins=WIDTHS, df_hz=10, psd_time_s=.5, moments_time_s=.1,
                         output=str(OUT), status='exploratory; historical validation already viewed',
                         target_count=len(targets), regular_count=len(ordinary), control_count=len(control),
                         no_breakdown_primary_kv=5, kv10_breakdown_status='not established per record')
    (OUT/'configuration.json').write_text(json.dumps(configuration, ensure_ascii=False, indent=2), encoding='utf-8')
    print(summary[summary.role == 'validation'].to_string(index=False), flush=True)


def make_plots(ordinary, ref, moments, choices):
    plt.rcParams.update({'font.family': 'Microsoft YaHei', 'axes.unicode_minus': False, 'font.size': 9})
    fig, axs = plt.subplots(2, 2, figsize=(14, 8), layout='constrained')
    for ax, ((med, kv), g) in zip(axs.flat, ordinary.groupby(['medium', 'kv'])):
        for r in g.itertuples():
            t, m, _ = moments[r.file]
            ax.plot(t, m[:, 7], lw=1, label=r.file[8:14], ls='-' if r.split == 'validation' else '--')
        ax.set(title=f'TC2 {"淡水" if med == "fresh" else "盐水"} {kv} kV | 5次普通布置',
               xlabel='采集时间 (s)', ylabel='CH8 0.1 s均值 (V)')
        ax.legend(ncol=3, fontsize=8); ax.grid(alpha=.2)
    fig.suptitle('CH8 全部常规重复记录 | 5 kV为主要低压对象；10 kV击穿状态未逐次确认\n虚线：发现记录；实线：历史留出（非新盲测）；未进行时间对齐')
    fig.savefig(OUT/'ch8_all_repeats.png', dpi=150); plt.close(fig)
    for med, kv in [('fresh', 5), ('salt', 5), ('fresh', 10), ('salt', 10)]:
        g = ordinary[(ordinary.medium == med) & (ordinary.kv == kv)].sort_values('file')
        specs = choices[(choices.medium == med) & (choices.kv == kv)].nlargest(3, 'discovery_score')
        fig, axs = plt.subplots(4, 5, figsize=(19, 10), layout='constrained', sharex='col', sharey='row')
        for col, r in enumerate(g.itertuples()):
            t, m, _ = moments[r.file]
            a, b = ref.loc[r.file, ['down_s', 'up_s']]
            axs[0, col].plot(t, m[:, 7], color='#222222', lw=1)
            axs[0, col].set_title(f'{r.file[8:14]} | {"发现" if r.split == "discovery" else "历史留出"}')
            with np.load(r.cache) as z:
                p = z['psd']
            tt = np.arange(len(p))*.5+.25
            for row, s in enumerate(specs.itertuples(), 1):
                k, h = int(s.center_hz//10), int(s.bins//2)
                rms = np.sqrt(p[:, int(s.ch)-1, k-h:k+h+1].sum(1)*10)*1e6
                axs[row, col].plot(tt, rms, lw=1.2, color=['#007c91','#b24c00','#7153a1'][row-1])
                if col == 0:
                    axs[row, col].set_ylabel(f'CH{s.ch} / {s.center_hz/1000:.2f} kHz\n{s.width_hz} Hz带宽 RMS (µV)')
            for ax in axs[:, col]:
                ax.axvspan(a, b, color='#81b88a', alpha=.13)
                ax.axvline(a, color='gray', lw=.7, ls=':'); ax.axvline(b, color='gray', lw=.7, ls=':')
                ax.grid(alpha=.15)
            axs[-1, col].set_xlabel('时间 (s)')
        axs[0, 0].set_ylabel('CH8 0.1 s均值 (V)')
        fig.suptitle(f'TC2 {"淡水" if med == "fresh" else "盐水"} {kv} kV | CH8参考与发现集最优3路候选\n绿色仅表示CH8下降/恢复之间，非独立电源真值；选出的频带不等于通过验证')
        fig.savefig(OUT/f'{med}_{kv}kv_ch8_rms.png', dpi=145); plt.close(fig)


if __name__ == '__main__':
    main()
