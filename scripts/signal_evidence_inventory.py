"""Index existing report text without treating index inclusion as verification."""
import csv
import hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'analysis/signal_global_portrait_20261125'


def main():
    OUT.mkdir(exist_ok=True)
    rows=[]
    for folder in ('analysis','experiments','docs'):
        for p in sorted((ROOT/folder).rglob('*.md')):
            if p.is_relative_to(OUT):continue
            raw=p.read_bytes()
            try:text=raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                rows.append(dict(path=str(p),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),
                    status='encoding_requires_review',headings='',claim_lines=''))
                continue
            lines=text.splitlines()
            headings=[s for s in lines if s.startswith('#')]
            matches=[s for s in lines if any(w in s for w in
                ('结论','修正','漂移','相干','阴性','阳性','不能','未检出','共模','混叠','削顶','非线性','灵敏度'))]
            status='historical_index_only' if 'legacy' in str(p) else 'indexed_not_raw_revalidated'
            rows.append(dict(path=str(p),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),
                status=status,headings=' | '.join(headings),claim_lines='\n'.join(matches)))
    with (OUT/'report_inventory.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['path','sha256','bytes','status','headings','claim_lines'])
        writer.writeheader();writer.writerows(rows)
    print('Indexed reports:',len(rows))
    print('Encoding review:',sum(r['status']=='encoding_requires_review' for r in rows))


if __name__=='__main__':main()
