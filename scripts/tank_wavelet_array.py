"""Frozen-band array ablation and finite-support multiscale edge audit."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pywt
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from tank_timed_search import OUT as PREVIOUS, PRE

OUT = PREVIOUS.parent / 'tank_wavelet_array_20261125'
DT = .5
BASELINE = (1., 3.)


def haar_edges(x, n):
    """Following minus preceding n-sample means at inter-sample boundaries."""
    x = np.asarray(x, float)
    result = np.full((len(x) + 1,) + x.shape[1:], np.nan)
    for k in range(n, len(x) - n + 1):
        result[k] = np.mean(x[k:k+n], axis=0) - np.mean(x[k-n:k], axis=0)
    return result


def causal_haar(x, n):
    """Recent minus older block, using no samples after the current index."""
    out = np.full_like(x, np.nan, dtype=float)
    for k in range(2*n-1, len(x)):
        out[k] = x[k-n+1:k+1].mean(axis=0) - x[k-2*n+1:k-n+1].mean(axis=0)
    return out


def best_pair(t, z):
    # Search the entire available record, not windows around nominal switches.
    choices = [(min(z[i], -z[j]), t[i], t[j])
               for i in range(len(t)) for j in range(i+1, len(t))
               if 2 <= t[j]-t[i] <= 12 and np.isfinite(z[i]) and np.isfinite(z[j])]
    return max(choices, default=(float('nan'), float('nan'), float('nan')))


def load_records(det, med, features):
    inv = pd.read_csv(PRE / 'split_manifest.csv')
    dataset = inv[(inv.detector == det) & ((inv.medium == 'control') |
                  ((inv.medium == med) & inv.kv.isin([5, 10])))]
    records, excluded = [], []
    for r in dataset.itertuples():
        channels = {int(v) for v in r.channels.split(';')}
        if not set(features.ch).issubset(channels):
            excluded.append(dict(file=r.file,split=r.split,kind=r.medium,
                unavailable_channels=';'.join(map(str,sorted(set(features.ch)-channels)))))
            continue
        with np.load(PREVIOUS / 'cache' / (r.file + '.npz')) as z:
            t = z['t']
            p = z['power'][:, features.ch.to_numpy()-1,
                           features['index'].to_numpy(), features.width_index.to_numpy()]
        x = 10*np.log10(np.maximum(p, 1e-30))
        baseline_mask = (t >= BASELINE[0]) & (t < BASELINE[1])
        if not baseline_mask.any():
            raise ValueError(f'No baseline samples: {r.file}')
        x -= np.median(x[baseline_mask], axis=0)
        y = np.full(len(t), -1)
        if r.medium == 'control':
            y[t >= 1] = 0
        else:
            y[(t >= 1) & (t < 3)] = 0
            y[(t >= 6) & (t < 10)] = 1
            y[t >= max(14, t[-1]-1)] = 0
        records.append((r, t, x, y))
    pd.DataFrame(excluded,columns=['file','split','kind','unavailable_channels']).to_csv(
        OUT/f'excluded_{det}_{med}.csv',index=False,encoding='utf-8-sig')
    return records


def variants(x, direction):
    oriented = x*direction
    values = {'single_first': x[:, :1], 'fusion': x,
              'common_median': np.median(oriented, axis=1)[:, None]}
    for j in range(x.shape[1]):
        values[f'leave_out_{j+1}'] = np.delete(x, j, axis=1)
    values['fusion_haar'] = np.column_stack([x] + [causal_haar(x, n) for n in (1, 2, 4)])
    return values


def run():
    OUT.mkdir(exist_ok=True,parents=True)
    (OUT/'configuration.json').write_text(json.dumps(dict(baseline_s=BASELINE,
        eval_start_s=4,dt_s=DT,haar_half_width_s=[.5,1,2],pywt_version=pywt.__version__,
        feature_source=str(PREVIOUS/'candidates.csv'),
        split_source=str(PRE/'split_manifest.csv')),indent=2),encoding='utf8')
    plt.rcParams.update({'font.family': 'Microsoft YaHei', 'axes.unicode_minus': False,
                        'font.size': 9})
    scores, pairs, models, thresholds, series = [], [], {}, [], []
    all_candidates = pd.read_csv(PREVIOUS / 'candidates.csv')
    for det in ('TC1', 'TC2'):
        for med in ('fresh', 'salt'):
            features = all_candidates[(all_candidates.detector == det) &
                                      (all_candidates.medium == med)].drop_duplicates('ch').head(4)
            records = load_records(det, med, features)
            direction = features.direction.to_numpy()
            data = [(r,t,variants(x,direction),y) for r,t,x,y in records]
            for name in data[0][2]:
                training = [(r,t,v[name],y) for r,t,v,y in data if r.split == 'discovery']
                masks = [(y >= 0) & (t >= 4) & np.isfinite(x).all(axis=1) for r,t,x,y in training]
                X = np.concatenate([v[2][m] for v,m in zip(training,masks)])
                Y = np.concatenate([v[3][m] for v,m in zip(training,masks)])
                weights = np.concatenate([np.full(m.sum(),1/m.sum()) for m in masks if m.any()])
                weights *= len(weights)/sum(m.any() for m in masks)
                pipe = make_pipeline(StandardScaler(), LogisticRegression(C=.1,class_weight='balanced'))
                pipe.fit(X,Y,logisticregression__sample_weight=weights)
                models[f'{det}_{med}_{name}'] = dict(features=features.to_dict('records'),
                    mean=pipe[0].mean_.tolist(),scale=pipe[0].scale_.tolist(),
                    coef=pipe[1].coef_.tolist(),intercept=pipe[1].intercept_.tolist())
                for r,t,v,y in data:
                    x = v[name]; valid = (t >= 4) & np.isfinite(x).all(axis=1)
                    p = np.full(len(t),np.nan);p[valid] = pipe.predict_proba(x[valid])[:,1]
                    for state in (0,1):
                        use = valid & (y == state)
                        if use.any():
                            scores.append(dict(detector=det,medium=med,method=name,file=r.file,
                                kind=r.medium,kv=r.kv,split=r.split,state=state,n=int(use.sum()),
                                correct=int(np.sum((p[use]>=.5)==state))))
                    if name in ('fusion','fusion_haar','single_first','common_median'):
                        series.extend(dict(detector=det,medium=med,method=name,file=r.file,
                            split=r.split,kind=r.medium,kv=r.kv,time_s=tt,score=pp)
                            for tt,pp in zip(t,p) if np.isfinite(pp))
            edge_data = []
            for r,t,x,y in records:
                edges = np.array([np.median(haar_edges(x*direction,n),axis=1) for n in (1,2,4)])
                edge_data.append((r,np.arange(len(t)+1)*DT,edges,x))
            null = np.stack([np.nanmax(np.abs(e),axis=1) for r,t,e,x in edge_data
                             if r.split == 'discovery' and r.medium == 'control'])
            limit = np.maximum(null.max(axis=0), .1)
            for n,lim in zip((1,2,4),limit):
                thresholds.append(dict(detector=det,medium=med,half_width_s=n*DT,threshold_db=lim))
            for r,t,e,x in edge_data:
                # Report each prespecified scale separately; no post-hoc best-scale vote.
                z = e/limit[:,None]
                for j,n in enumerate((1,2,4)):
                    strength,on,off = best_pair(t,z[j])
                    pairs.append(dict(detector=det,medium=med,file=r.file,kind=r.medium,kv=r.kv,
                        split=r.split,half_width_s=n*DT,strength=strength,detected=strength>1,
                        rise_s=on,fall_s=off))
            plot_examples(det,med,records,features,limit)
            if det == 'TC1' and med == 'salt':
                plot_pair_audit(records,features,limit)
            print(det,med,'done',flush=True)
    pd.DataFrame(scores).to_csv(OUT/'ablation_files.csv',index=False,encoding='utf-8-sig')
    summary = pd.DataFrame(scores).query('split=="validation"').groupby(
        ['detector','medium','method','kind','kv','state'])[['n','correct']].sum().reset_index()
    summary.to_csv(OUT/'ablation_summary.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(pairs).to_csv(OUT/'edge_pairs.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(thresholds).to_csv(OUT/'edge_thresholds.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(series).to_csv(OUT/'replay.csv',index=False,encoding='utf-8-sig')
    (OUT/'models.json').write_text(json.dumps(models,indent=2),encoding='utf8')
    plot_ablation(summary)


def plot_pair_audit(records,features,limit):
    chosen = sorted([v for v in records if v[0].split == 'validation' and
                     v[0].medium == 'salt'],key=lambda v:(v[0].kv,v[0].start))
    fig,axes = plt.subplots(2,3,figsize=(15,7),layout='constrained')
    for ax,(r,t,x,y) in zip(axes.flat,chosen):
        common = np.median(x*features.direction.to_numpy(),axis=1)
        e = np.median(haar_edges(x*features.direction.to_numpy(),2),axis=1)/limit[1]
        strength,rise,fall = best_pair(np.arange(len(t)+1)*DT,e)
        ax.plot(t,common,color='#286e82',lw=1.5,label='四路定向中位数')
        ax.axvline(5,color='.5',ls=':',label='约略5/12s');ax.axvline(12,color='.5',ls=':')
        ax.axvline(rise,color='#b95136',ls='--',label=f'算法上升{rise:g}s')
        ax.axvline(fall,color='#784994',ls='--',label=f'算法下降{fall:g}s')
        ax.set(title=f'{r.kv} kV | {r.file[:21]}\n边沿对阈值比={strength:.2f}',
               xlabel='采集时间(s)',ylabel='频带功率变化(dB)')
        ax.legend(fontsize=8);ax.grid(alpha=.2)
    fig.suptitle('TC1盐水全部6条留出记录：边沿对不是已确认开关时刻｜固定单侧1s Haar')
    fig.savefig(OUT/'pair_timing_audit_TC1_salt.png',dpi=145);plt.close(fig)


def plot_examples(det,med,records,features,limit):
    # First chronological validation example, not the best-looking response.
    chosen = []
    for kind,kv in [('control',0),(med,5),(med,10)]:
        eligible = [v for v in records if v[0].split == 'validation' and
                    v[0].medium == kind and (kind == 'control' or v[0].kv == kv)]
        if eligible: chosen.append(sorted(eligible,key=lambda v:v[0].start)[0])
    fig,axes = plt.subplots(3,len(chosen),figsize=(15,9),layout='constrained',squeeze=False)
    for col,(r,t,x,y) in enumerate(chosen):
        common = np.median(x*features.direction.to_numpy(),axis=1)
        ax = axes[0,col]
        for j,ch in enumerate(features.ch):ax.plot(t,x[:,j],lw=.9,label=f'CH{ch}')
        ax.plot(t,common,color='black',lw=1.5,label='定向通道中位数')
        ax.set(title=f'{det}/{r.medium}/{r.kv} kV\n{r.file[:21]}',ylabel='相对初始频带功率(dB)')
        ax.legend(fontsize=7,ncol=2);ax.grid(alpha=.2)
        e = np.array([np.median(haar_edges(x*features.direction.to_numpy(),n),axis=1) for n in (1,2,4)])
        et = np.arange(len(t)+1)*DT
        for j,n in enumerate((1,2,4)):
            axes[1,col].plot(et,e[j]/limit[j],label=f'单侧{n*DT:g}s')
        axes[1,col].axhline(1,color='.4',ls='--');axes[1,col].axhline(-1,color='.4',ls='--')
        axes[1,col].set(ylabel='Haar差分/背景训练最大值');axes[1,col].legend(fontsize=8)
        scales = np.linspace(1,2,21)
        coeff,_ = pywt.cwt(common,scales,'gaus1',sampling_period=DT,method='conv')
        # Conservative full wavelet support; padding-dependent coefficients stay hidden.
        for j,s in enumerate(scales):
            coeff[j,(t-t[0]<5*s*DT)|(t[-1]-t<5*s*DT)] = np.nan
        bound = np.nanmax(np.abs(coeff))
        im = axes[2,col].pcolormesh(t,scales*DT,coeff,shading='nearest',cmap='RdBu_r',vmin=-bound,vmax=bound)
        axes[2,col].set(xlabel='采集时间(s)',ylabel='gaus1尺度参数(s)')
        axes[2,col].set_facecolor('#dddddd');fig.colorbar(im,ax=axes[2,col],label='CWT系数(非电压)')
        for ax in axes[:,col]:
            ax.axvline(5,color='.4',ls=':');ax.axvline(12,color='.4',ls=':');ax.set_xlim(0,t[-1]+DT/2)
    fig.suptitle('固定频带的多尺度调查｜首条留出背景、5/10kV｜虚线仅为约略操作时间；灰区为边界无效区')
    fig.savefig(OUT/f'wavelet_{det}_{med}.png',dpi=145);plt.close(fig)


def plot_ablation(df):
    fig,axes = plt.subplots(2,2,figsize=(14,8),layout='constrained')
    names = ['single_first','common_median','fusion','fusion_haar']
    for ax,(det,med) in zip(axes.flat,[(d,m) for d in ('TC1','TC2') for m in ('fresh','salt')]):
        sub = df[(df.detector==det)&(df.medium==med)]
        for offset,label,mask,color in [(-.2,'背景窗正确率',sub.kind=='control','#527782'),
                                      (.2,'名义开启窗检出率',sub.state==1,'#ba6947')]:
            grouped = sub[mask].groupby('method')[['correct','n']].sum().reindex(names)
            ax.bar(np.arange(4)+offset,grouped.correct/grouped.n,width=.36,color=color,label=label)
            for j,(_,r) in enumerate(grouped.iterrows()):
                ax.text(j+offset,r.correct/r.n+.015,f'{int(r.correct)}/{int(r.n)}',ha='center',fontsize=8)
        ax.set_xticks(range(4),['首选单路','定向中位数','四路融合','融合+因果Haar'])
        ax.set(title=f'{det}/{med}',ylim=(0,1.15),ylabel='窗口比例');ax.legend(fontsize=8,loc='lower left')
    fig.suptitle('同一训练/留出划分和评分窗(t>=4s)｜相关窗口，不是独立试验成功率')
    fig.savefig(OUT/'ablation.png',dpi=145);plt.close(fig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline',type=float,nargs=2,default=BASELINE)
    parser.add_argument('--output-dir',type=Path,default=OUT)
    args = parser.parse_args()
    if not 0 <= args.baseline[0] < args.baseline[1] <= 4:
        parser.error('Baseline must lie before the evaluation start at 4 s')
    BASELINE = tuple(args.baseline)
    OUT = args.output_dir
    run()
