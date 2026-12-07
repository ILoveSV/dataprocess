"""Descriptive reaggregation of existing background estimates; no raw rescan."""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'analysis/background_cross_experiment_20261125'


def main():
    OUT.mkdir(exist_ok=True)
    d = pd.read_csv(ROOT/'analysis/background_period_inventory/per_record_fundamentals.csv')
    d = d[d.family.isin(['pump','tank_electric','battery_calibration'])].copy()
    d['within_record_span_hz'] = d.max_hz-d.min_hz
    rows = []
    for (family,det),g in d.groupby(['family','detector']):
        regular = g[(g['shape']=='ordinary') & g.verified]
        rows.append(dict(family=family,detector=det,background_records=g.key.nunique(),
            ordinary_channel_records=int((g['shape']=='ordinary').sum()),
            confirmed_comb_channel_records=len(regular),
            median_within_record_frequency_span_hz=regular.within_record_span_hz.median(),
            median_ordinary_rms_mv=regular.rms_mv.median(),
            median_ordinary_mean_span_mv=regular.mean_span_mv.median()))
    summary = pd.DataFrame(rows)
    summary.to_csv(OUT/'background_summary.csv',index=False,encoding='utf-8-sig')
    common = pd.read_csv(ROOT/'analysis/background_period_inventory/common_drift_fingerprint.csv')
    common = common.merge(d[['key','family','group']].drop_duplicates(),on='key',validate='one_to_one')
    rows=[]
    for (family,det,day,group),g in common.groupby(['family','detector','day','group']):
        g=g.sort_values('key')
        if len(g)<2:continue
        a,b=g.iloc[0],g.iloc[-1]
        dates = pd.Series([str(a.key),str(b.key)]).str.extract(r'^(\d{14})(?:_|$)',expand=False)
        dates = pd.to_datetime(dates,format='%Y%m%d%H%M%S',errors='coerce')
        elapsed=(dates.iloc[1]-dates.iloc[0]).total_seconds()/60
        rows.append(dict(family=family,detector=det,day=day,group=group,records=len(g),
                         first_key=a.key,last_key=b.key,elapsed_min=elapsed,
                         first_to_last_common_shift_pct=100*(b.common_scale/a.common_scale-1),
                         common_scale_span_pct=100*(g.common_scale.max()-g.common_scale.min())/a.common_scale,
                         median_channel_residual_pct=g.median_residual_pct.median()))
    pd.DataFrame(rows).to_csv(OUT/'within_group_drift.csv',index=False,encoding='utf-8-sig')
    print(summary.to_string(index=False))
    print(pd.DataFrame(rows).drop(columns='group').to_string(index=False))


if __name__=='__main__':main()
