"""Descriptive transfer of fixed weak and historical battery bands, no retuning."""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import sys
from tank_tc2_lowkv_audit import OUT, PRE, levels
from tank_tc2_reference import coefficient


def main():
    plot_kv = 5 if '--5kv' in sys.argv else 10
    inv = pd.read_csv(PRE/'split_manifest.csv')
    inv = inv[(inv.detector == 'TC2') & inv.kv.isin([5, 10]) & ~inv.group.str.contains('屏蔽')]
    refs = pd.read_csv(OUT/'ch8_reference.csv').set_index('file')
    rows = []
    fig, axs = plt.subplots(2, 5, figsize=(18, 6), layout='constrained', sharex='col')
    plt.rcParams.update({'font.family': 'Microsoft YaHei', 'axes.unicode_minus': False})
    col = 0
    for r in inv.itertuples():
        with np.load(r.cache) as z:
            p, m = z['psd'], z['mean']
        t = np.arange(len(p))*.5+.25
        a, b = refs.loc[r.file, ['down_s', 'up_s']]
        for ch, center, bins in [(1, 163200, 101), (6, 42230, 7)]:
            k, h = center//10, bins//2
            y = np.sqrt(p[:, ch-1, k-h:k+h+1].sum(1)*10)*1e6
            bef, mid, aft = levels(t, y, a, b)
            effect = float(coefficient((20*np.log10(y))[:,None,None], a, b)[0,0])
            rows.append(dict(file=r.file, medium=r.medium, kv=r.kv, ch=ch, center_hz=center,
                             before_uv=bef, during_uv=mid, after_uv=aft, effect_db=effect,
                             during_vs_before_db=20*np.log10(mid/bef),
                             during_vs_after_db=20*np.log10(mid/aft)))
            if r.medium == 'fresh' and r.kv == plot_kv and ch == 1:
                axs[0,col].plot(np.arange(len(m))*.1+.05, m[:,7], color='black')
                axs[0,col].set_title(r.file[8:14]+' | '+r.split)
                axs[1,col].plot(t, y, color='#007c91')
                axs[1,col].set_xlabel('Time (s)')
                for ax in axs[:,col]:
                    ax.axvspan(a,b,color='#81b88a',alpha=.15); ax.grid(alpha=.2)
                col += 1
    axs[0,0].set_ylabel('CH8 mean (V)')
    axs[1,0].set_ylabel('CH1 163.2 kHz RMS (uV)')
    fig.suptitle(f'TC2 fresh water {plot_kv} kV: weak CH1 candidate, 1010 Hz integration\nBand selected from 10 kV training files; each panel has its own voltage scale; exploratory only')
    fig.savefig(OUT/f'fresh_{plot_kv}kv_ch1_weak_candidate.png', dpi=145); plt.close(fig)
    d = pd.DataFrame(rows)
    d.to_csv(OUT/'fixed_band_transfer.csv', index=False, encoding='utf-8-sig')
    print(d.groupby(['medium','kv','ch'])[['before_uv','during_uv','after_uv','effect_db',
                                        'during_vs_before_db','during_vs_after_db']].median().to_string())


if __name__ == '__main__':
    main()
