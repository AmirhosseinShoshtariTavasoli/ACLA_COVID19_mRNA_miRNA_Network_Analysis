"""Metadata-only eligibility audit. Run from Phase2 with py -3.12.
No expression-table parsing, no Phase1 access, no outcome analysis.
"""
import csv, gzip, hashlib, io, json, re, sys, time, urllib.request, zipfile
from datetime import datetime, timezone
from pathlib import Path

SERIES = {'GSE220076':'validation_mrna','GSE220077':'validation_mirna',
          'GSE243217':'discovery_mrna','GSE243218':'discovery_mirna'}

def matrix_url(acc):
    return f'https://ftp.ncbi.nlm.nih.gov/geo/series/{acc[:-3]}nnn/{acc}/matrix/{acc}_series_matrix.txt.gz'

def fetch_header(acc):
    url=matrix_url(acc)
    for attempt in range(3):
        try:
            request=urllib.request.Request(url,headers={'User-Agent':'Python GEO metadata audit (academic research)'})
            with urllib.request.urlopen(request,timeout=90) as response:
                with gzip.GzipFile(fileobj=response) as gz:
                    lines=[]; total=0
                    for line in gz:
                        if line.startswith(b'!series_matrix_table_begin'):
                            return b''.join(lines),url
                        total+=len(line)
                        if total>16_000_000: raise ValueError('Metadata exceeded safety limit')
                        lines.append(line)
                    raise ValueError('Matrix table boundary not found')
        except Exception as e:
            if attempt==2: raise RuntimeError(f'{acc}: {e}') from e
            time.sleep(2**attempt)

def parse_header(raw, acc):
    fields={}; series={}
    for line in raw.decode('utf-8-sig').splitlines():
        if not line.startswith(('!Sample_','!Series_')): continue
        parts=next(csv.reader([line],delimiter='\t',quotechar='"'))
        key=parts[0]; values=parts[1:]
        (fields if key.startswith('!Sample_') else series).setdefault(key,[]).append(values)
    gsm=fields['!Sample_geo_accession'][0]; titles=fields['!Sample_title'][0]
    if len(gsm)!=len(titles) or len(set(gsm))!=len(gsm) or not all(re.fullmatch(r'GSM\d+',x) for x in gsm):
        raise ValueError(f'{acc}: invalid sample axis')
    records=[]
    for i,(g,t) in enumerate(zip(gsm,titles)):
        row={'series':acc,'gsm':g,'title':t,'metadata':{}}
        for k,arrays in fields.items():
            if k in ('!Sample_geo_accession','!Sample_title'): continue
            for vals in arrays:
                if len(vals)!=len(gsm): raise ValueError(f'{acc}: malformed field {k}')
                row['metadata'].setdefault(k,[]).append(vals[i])
        records.append(row)
    return records,series

def subjects(rows, prefix):
    ids={}; unmatched=[]
    for row in rows:
        match=re.fullmatch(prefix+r'_(\d+)_T1',row['title'].strip(),re.I)
        if not match: unmatched.append(row['gsm']); continue
        key=match.group(1)
        if key in ids: raise ValueError(f'duplicate subject {key} in {prefix}')
        ids[key]=row
    return ids,unmatched

def write_csv(path, rows, columns):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=columns); w.writeheader(); w.writerows(rows)

def main():
    root=Path(__file__).resolve().parents[1]
    out=root/'Results'/'Step10A_External_Cohort_Metadata_Audit'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    out.mkdir(parents=True,exist_ok=False)
    summary={'status':'METADATA_AUDIT_REVIEW_REQUIRED','series':{},'errors':[], 'expression_parsed':False,'phase1_access':False,
             'design':'GSE220078 candidate for COVID-only association transport and severity analysis; not case-control replication.'}
    records={}; allrows=[]
    for acc,role in SERIES.items():
        try:
            raw,url=fetch_header(acc)
            (out/f'{acc}_metadata_header.txt').write_bytes(raw)
            rows,series=parse_header(raw,acc); records[acc]=rows; allrows.extend(rows)
            keys=sorted({x.split(':',1)[0].strip() for r in rows for k,vs in r['metadata'].items() if k.startswith('!Sample_characteristics') for x in vs if ':' in x})
            summary['series'][acc]={'role':role,'samples':len(rows),'url':url,'header_sha256':hashlib.sha256(raw).hexdigest(),'characteristic_keys':keys,'series_metadata':series}
            print(acc, len(rows),'samples; keys:',keys)
        except Exception as e:
            summary['errors'].append(str(e)); print('ERROR',e)
    (out/'sample_metadata.json').write_text(json.dumps(allrows,indent=2,ensure_ascii=False),encoding='utf-8')
    pairs=[]
    try:
        a,ua=subjects(records['GSE220076'],'mRNA'); b,ub=subjects(records['GSE220077'],'miRNA')
        shared=sorted(set(a)&set(b),key=int)
        for subject in shared:
            ar,br=a[subject],b[subject]
            pairs.append({'subject_id':subject,'mrna_gsm':ar['gsm'],'mirna_gsm':br['gsm'],'mrna_title':ar['title'],'mirna_title':br['title']})
        summary['pairing']={'pairs':len(shared),'unmatched_mrna_ids':sorted(set(a)-set(b)), 'unmatched_mirna_ids':sorted(set(b)-set(a)), 'unparsed_mrna_gsm':ua,'unparsed_mirna_gsm':ub}
        val={r['gsm'] for acc in ('GSE220076','GSE220077') for r in records[acc]}
        disc={r['gsm'] for acc in ('GSE243217','GSE243218') for r in records[acc]}
        summary['discovery_gsm_overlap']=sorted(val&disc)
        if len(shared)!=96 or ua or ub or set(a)!=set(b) or val&disc: summary['errors'].append('Unexpected pairing or accession overlap; manual review required')
    except Exception as e: summary['errors'].append(str(e))
    write_csv(out/'paired_subjects.csv',pairs,['subject_id','mrna_gsm','mirna_gsm','mrna_title','mirna_title'])
    summary['limitations']=['Zero GSM overlap does not by itself prove participant independence; check study recruitment provenance.', 'ICU/covariate availability and count-file mapping require separate verification.', 'No healthy controls in candidate study design. No external expression accessed analytically.']
    if summary['errors']: summary['status']='METADATA_AUDIT_BLOCKED_REVIEW_REQUIRED'
    (out/'step10a_summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    bundle=out/'Step10A_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.iterdir()):
            if f!=bundle: z.write(f,f.name)
    print('\n=== PHASE II / STEP 10A ==='); print('Status:',summary['status']); print('Pairs:',len(pairs),'| GSM overlap:',summary.get('discovery_gsm_overlap','unknown')); print('Errors:',len(summary['errors'])); print('Upload:',bundle)
    return 1 if summary['errors'] else 0

if __name__=='__main__': sys.exit(main())
