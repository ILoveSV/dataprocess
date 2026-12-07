"""Compare representative 5 kV signals without implying cross-record sync."""
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

from tank_tc2_lowkv_audit import OUT, PRE, levels

ANALYSIS = OUT.parent
SMU = ANALYSIS / 'smu_comprehensive_20261124'
TC1 = '20261117145000.492232-1.tdms'
TC2 = '20261113145305.730760-1.tdms'
SMU_TAG = '3142438d684b'


def band_rms(psd, channel, center, bins=101):
    k, h = center//10, bins//2
    return np.sqrt(psd[:, channel-1, k-h:k+h+1].sum(axis=1)*10)*1e6


def main():
    inv = pd.read_csv(PRE/'split_manifest.csv').set_index('file')
    ref = pd.read_csv(OUT/'ch8_reference.csv').set_index('file').loc[TC2]
    edges = pd.read_csv(ANALYSIS/'tank_wavelet_array_20261125/edge_pairs.csv')
    edge, = edges[(edges.file == TC1) & (edges.half_width_s == 1) & edges.detected].itertuples()
    smu_matches = pd.read_csv(SMU/'local_projection_features.csv')
    sr, = smu_matches[(smu_matches.tag == SMU_TAG) & (smu_matches.end_s == 10)].itertuples()
    with np.load(SMU/'local_projection'/f'{SMU_TAG}.npz') as z:
        ts, offset = z['t'], z['offset_na']
    offbase = np.nanmedian(offset[ts < 1])
    smu_late = np.nanargmax(np.where(ts > sr.local_offset_min_time_s+2, offset, np.nan))
    smu_late_rel = ts[smu_late]-sr.local_offset_min_time_s
    with np.load(inv.loc[TC1, 'cache']) as z:
        p1 = z['psd']
    with np.load(inv.loc[TC2, 'cache']) as z:
        p2, ch8 = z['psd'], z['mean'][:, 7]
    t1, t2 = [np.arange(len(p))*.5+.25 for p in (p1, p2)]
    t8 = np.arange(len(ch8))*.1+.05
    tc2_bands = band_rms(p2, 1, 163200)
    up_rel = ref.up_s-ref.down_s
    fall_rel = edge.fall_s-edge.rise_s

    plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,'font.size':11})
    fig, (ax8, ax1, ax_smu, ax_tc1) = plt.subplots(
        4, 1, sharex=True, figsize=(13, 10.1), gridspec_kw={'height_ratios':[1,1,1,1.18]})
    fig.subplots_adjust(left=.12, right=.97, bottom=.095, top=.885, hspace=.60)
    fig.suptitle('水塔 5 kV：TC2 CH8、TC2 普通通道、源表与 TC1 普通通道', fontsize=17, y=.974)
    fig.text(.5,.932,'A、B 为同一文件、同一时间轴；C、D 是独立记录，各自设定零点',ha='center',fontsize=11)
    fig.text(.5,.033,'不同面板的零点不代表同一次操作，不能据此比较传播延迟；各纵轴为该读出路径的实测单位。',ha='center',fontsize=10)

    def format_axis(ax, title, ylabel):
        ax.set_title(title, loc='left', fontsize=11, pad=9)
        ax.set_ylabel(ylabel)
        ax.grid(alpha=.18)
        ax.axvline(0, c='#42494d', lw=1.15, ls='--')
        ax.tick_params(axis='x',labelbottom=True)
        ax.spines[['top','right']].set_visible(False)

    def label(ax, t, s, *, horizontal='left', y=.94):
        ax.annotate(s, (t, y), xycoords=('data','axes fraction'), xytext=(5 if horizontal=='left' else -5,0),
                    textcoords='offset points', va='top', ha=horizontal, fontsize=9,
                    bbox=dict(facecolor='white', edgecolor='none', alpha=.90, pad=2))

    for ax in (ax8,ax1):
        ax.axvspan(0,up_rel,color='#acd4b5',alpha=.29)
        ax.axvline(up_rel,c='#42494d',lw=1.15,ls=':')
    ax8.plot(t8-ref.down_s,ch8,c='#263742',lw=1.8)
    format_axis(ax8,'A  TC2 CH8 时域 | 淡水 5 kV | 11-13 14:53:05','0.1 s均值 (V)')
    label(ax8,0,f'CH8下降 | 原时间 {ref.down_s:.1f} s')
    label(ax8,up_rel,f'CH8恢复 | 原时间 {ref.up_s:.1f} s',horizontal='right')

    x2 = t2-ref.down_s
    ax1.plot(x2,tc2_bands,c='#007887',lw=1.45)
    vals = levels(t2,tc2_bands,ref.down_s,ref.up_s)
    segments = [(x2[0],-.5),(.5,up_rel-.5),(up_rel+.5,x2[-1])]
    for idx,((a,b),val) in enumerate(zip(segments,vals)):
        ax1.hlines(val,a,b,color='#a34319',lw=2.2)
        ax1.annotate(f'{val:.2f}', ((a+b)/2,val), xytext=(0,-12 if idx<2 else -13),
                     textcoords='offset points', ha='center', fontsize=9,color='#8d3515',
                     bbox=dict(facecolor='white',edgecolor='none',alpha=.80,pad=1))
    format_axis(ax1,'B  TC2 CH1 | 163.20 kHz、带宽 1.01 kHz | 与 A 同步，仅为偏强示例','带内 RMS (µV)')
    label(ax1,up_rel,'CH8恢复，同 A', horizontal='right')
    label(ax1,0,'CH8下降，同 A')

    ax_smu.plot(ts-sr.local_offset_min_time_s,offset-offbase,c='#a44723',lw=1.4,marker='.',ms=2.2)
    ax_smu.axhline(0,c='#a1a9ac',lw=.7)
    format_axis(ax_smu,'C  TC1 源表单通道 | 盐水 5 kV、标注 1.7 m | 第5次（组内中位响应）','慢电平偏移 (nA)')
    label(ax_smu,0,f'电流负峰 | 原时间 {sr.local_offset_min_time_s:.2f} s')
    ax_smu.scatter([0],[-sr.local_offset_negative_na],s=22,c='#a44723',zorder=5)
    ax_smu.annotate(f'{-sr.local_offset_negative_na:.2f} nA', (0,-sr.local_offset_negative_na),
                    xytext=(9,4), textcoords='offset points',fontsize=9,color='#8d3515')
    ax_smu.axvline(smu_late_rel,c='#42494d',lw=1.15,ls=':')
    label(ax_smu,smu_late_rel,f'后段正峰 | 原时间 {ts[smu_late]:.2f} s',horizontal='right')

    for channel,center,color in [(5,98000,'#007887'),(7,97900,'#b5501f'),(11,98100,'#725499')]:
        ax_tc1.plot(t1-edge.rise_s,band_rms(p1,channel,center),lw=1.55,c=color,
                    label=f'CH{channel} | {center/1000:.1f} kHz')
    ax_tc1.axvline(fall_rel,c='#42494d',lw=1.15,ls=':')
    format_axis(ax_tc1,'D  TC1 普通通道 | 盐水 5 kV、正北 1.6 m | 11-17 14:50:00（带宽均为 1.01 kHz）','带内 RMS (µV)')
    label(ax_tc1,0,f'共同RMS上升候选\n原时间 {edge.rise_s:.1f} s',horizontal='right')
    label(ax_tc1,fall_rel,f'RMS回落候选\n原时间 {edge.fall_s:.1f} s',horizontal='right')
    ax_tc1.set_ylim(top=ax_tc1.get_ylim()[1]+18)
    ax_tc1.legend(loc='upper center',ncol=3,fontsize=9,frameon=False)
    ax_tc1.set(xlim=(-5,12),xlabel='相对各面板标注参考点的时间 (s)')
    ax_tc1.xaxis.set_major_locator(MultipleLocator(2))
    for ext in ('png','pdf'):
        fig.savefig(OUT/f'5kv_event_aligned_comparison.{ext}',dpi=180)
    plt.close(fig)

    rows = [dict(panel='A/B', recording=TC2, data_source=inv.loc[TC2,'source'],
                 anchor='CH8 falling edge', anchor_s=ref.down_s,
                 secondary='CH8 rising recovery', secondary_s=ref.up_s),
            dict(panel='C', recording='5kV-5.csv', data_source=sr.source,
                 anchor='SMU negative peak after local 50 Hz fit', anchor_s=sr.local_offset_min_time_s,
                 secondary='Later positive peak, not switch truth', secondary_s=ts[smu_late]),
            dict(panel='D', recording=TC1, data_source=inv.loc[TC1,'source'],
                 anchor='Common 98 kHz band envelope rise (1 s Haar)', anchor_s=edge.rise_s,
                 secondary='Band envelope fall candidate, not switch truth', secondary_s=edge.fall_s)]
    pd.DataFrame(rows).to_csv(OUT/'5kv_event_aligned_markers.csv',index=False,encoding='utf-8-sig')
    print(f'TC2 CH1 before/middle/after: {vals} uV; TC1 edges: {edge.rise_s}, {edge.fall_s} s; SMU peak: {sr.local_offset_min_time_s} s')


if __name__ == '__main__':
    main()
