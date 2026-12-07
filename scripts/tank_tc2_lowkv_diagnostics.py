"""Local spectrum and bandwidth checks for selected low-kV candidates."""
import numpy as np
import pandas as pd
import sys
import matplotlib.pyplot as plt
from tank_tc2_lowkv_audit import OUT, PRE, levels


def main():
    inv = pd.read_csv(PRE/'split_manifest.csv').set_index('file')
    refs = pd.read_csv(OUT/'ch8_reference.csv').set_index('file')
    cases = [
        ('20261113144318.962203-1.tdms', 4, 184700, 1010),
        ('20261115162411.437235-1.tdms', 12, 23830, 1010),
        ('20261113151614.381420-1.tdms', 4, 4810, 310),
        ('20261113152112.836523-1.tdms', 4, 4810, 310),
    ]
    suffix = ''
    if '--ch1' in sys.argv:
        cases = [
            ('20261113151614.381420-1.tdms', 1, 163200, 1010),
            ('20261113152112.836523-1.tdms', 1, 163200, 1010),
        ]
        suffix = '_ch1'
    plt.rcParams.update({'font.family': 'Microsoft YaHei', 'axes.unicode_minus': False, 'font.size': 9})
    fig, axs = plt.subplots(4, len(cases), figsize=(4.5*len(cases), 12), layout='constrained')
    rows = []
    for col, (file, ch, center, width) in enumerate(cases):
        with np.load(inv.loc[file, 'cache']) as z:
            p = z['psd'][:, ch-1]
            m = z['mean'][:, 7]
        t = np.arange(len(p))*.5+.25
        tm = np.arange(len(m))*.1+.05
        f = np.arange(p.shape[-1])*10
        on, off = refs.loc[file, ['down_s', 'up_s']]
        show = (f >= center-1800) & (f <= center+1800)
        sel = abs(f-center) <= (width-10)/2
        wide = abs(f-center) <= 1500
        narrow_rms = np.sqrt(p[:, sel].sum(1)*10)*1e6
        wide_rms = np.sqrt(p[:, wide].sum(1)*10)*1e6
        axs[0, col].plot(tm, m, color='black')
        axs[0, col].set_title(f'{file[8:14]} | {inv.loc[file,"medium"]} {inv.loc[file,"kv"]} kV\nCH{ch} / {center/1000:.2f} kHz')
        axs[0, col].set_ylabel('CH8 均值 (V)')
        db = 10*np.log10(np.maximum(p[:, show], 1e-30))
        im = axs[1, col].pcolormesh(t, f[show]/1000, db.T, shading='auto', cmap='viridis')
        for edge in [center-(width-10)/2, center+(width-10)/2]:
            axs[1, col].axhline(edge/1000, color='white', ls='--', lw=.8)
        axs[1, col].set_ylabel('频率 (kHz)'); fig.colorbar(im, ax=axs[1,col], label='PSD (dB re V²/Hz)')
        for y, label, color in [(narrow_rms, f'{width} Hz候选带', '#b14806'),
                                (wide_rms, '3010 Hz宽带', '#087b8d')]:
            a, b, c = levels(t, y, on, off)
            axs[2, col].plot(t, 20*np.log10(y/a), label=label, color=color)
            rows.append(dict(file=file, ch=ch, center_hz=center, bandwidth=label,
                             before_uv=a, during_uv=b, after_uv=c,
                             during_vs_before_db=20*np.log10(b/a),
                             during_vs_after_db=20*np.log10(b/c),
                             both_sides_increase=bool(b > a and b > c)))
        axs[2, col].set_ylabel('相对前段 RMS (dB)'); axs[2, col].legend(fontsize=8)
        for mask, label in [(t<on-.5, '前段'), ((t>=on+.5)&(t<off-.5), '中段'), (t>=off+.5, '后段')]:
            axs[3, col].plot(f[show]/1000, 10*np.log10(np.maximum(p[mask][:,show].mean(0), 1e-30)), label=label)
        axs[3, col].set(xlabel='频率 (kHz)', ylabel='PSD (dB re V²/Hz)'); axs[3,col].legend(fontsize=8)
        for ax in axs[:3, col]:
            ax.axvline(on, color='gray', lw=.8, ls=':'); ax.axvline(off, color='gray', lw=.8, ls=':')
            ax.set_xlabel('时间 (s)')
        for ax in axs[:, col]:
            ax.grid(alpha=.15)
    fig.suptitle('候选复核：CH8时间参考、局部谱形、带宽敏感性及前中后频谱\n谱峰跨越积分边界或关闭后不恢复，均不能直接称为通断幅值响应')
    fig.savefig(OUT/f'local_spectrum_audit{suffix}.png', dpi=145); plt.close(fig)
    pd.DataFrame(rows).to_csv(OUT/f'local_spectrum_audit{suffix}.csv', index=False, encoding='utf-8-sig')
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == '__main__':
    main()
