"""Phase II Step 11B: assemble paired raw counts without mapping or filtering."""
from pathlib import Path
from datetime import datetime, timezone
import csv, gzip, hashlib, io, json, re, tarfile, zipfile
from collections import Counter
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    '10A': ('Step10A_External_Cohort_Metadata_Audit','20261214T195840_121344Z','59fdf630882aeac92b1922d0b1a23eb74364e98e06d25d7674456ca7b96a2f9f'),
    '10B': ('Step10B_External_Archive_Acquisition','20261214T200158_825279Z','968ed7bef72dc6be0e6bf5fb2ba8fd66a34565dcf61c29eca911ec00e59d51c1'),
    '11A': ('Step11A_External_Count_Format_Audit','20261214T200607_805425Z','a094f52967dfb4d95720f53eab08cabe518c87fea7069bf81fa5a7b1f8e0c191'),
}
SERIES={'GSE220076':('mrna',65988),'GSE220077':('mirna',2903)}
LIMIT=64*1024*1024

def require(ok,msg):
    if not ok: raise ValueError(msg)

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def rows(z,n):
    return list(csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig'))))

def source(key):
    stage,run,digest=SOURCES[key]
    p=ROOT/'Results'/stage/run/f'Step{key}_review_bundle.zip'
    require(sha(p)==digest,f'Step {key} reviewed ZIP hash mismatch')
    z=zipfile.ZipFile(p)
    require(z.testzip() is None,f'Step {key} CRC error')
    return z

def parse(raw,n):
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f: data=f.read(LIMIT+1)
    require(len(data)<=LIMIT,'Decompression limit exceeded')
    ids=[]; values=[]; seen=set()
    for i,line in enumerate(data.decode('utf-8-sig',errors='strict').splitlines(),1):
        if not line.strip(): continue
        a=line.split('\t')
        require(len(a)==2,f'Unexpected format at row {i}')
        ident,value=(s.strip() for s in a)
        require(bool(ident) and ident not in seen,f'Empty or duplicate ID at row {i}')
        require(re.fullmatch(r'[0-9]+',value) is not None,f'Noninteger count at row {i}')
        v=int(value)
        # Conservative bound also protects downstream int64 sums.
        require(v<=10**12,f'Count outside supported range at row {i}')
        seen.add(ident); ids.append(ident); values.append(v)
    require(len(ids)==n,f'Feature count mismatch: {len(ids)} vs {n}')
    return ids,np.asarray(values,dtype=np.int64)

def align(ids,values,reference):
    require(len(ids)==len(reference) and set(ids)==set(reference),'Feature set mismatch')
    if ids==reference: return values
    index={x:i for i,x in enumerate(ids)}
    return values[[index[x] for x in reference]]

def id_class(x,kind):
    if kind=='mrna':
        if re.fullmatch(r'ENSG[0-9]+',x): return 'ensembl_gene_unversioned'
        if re.fullmatch(r'ENSG[0-9]+\.[0-9]+',x): return 'ensembl_gene_versioned'
        if x.startswith('__'): return 'possible_summary_row'
        return 'other_unmapped'
    if re.fullmatch(r'hsa-(?:miR|let)-.+-[35]p',x): return 'human_arm_named'
    if re.fullmatch(r'hsa-(?:miR|let)-.+',x): return 'human_other_name'
    return 'other_unmapped'

def write(path,headers,records):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f); w.writerow(headers); w.writerows(records)

def main():
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    out=ROOT/'Results'/'Step11B_External_Count_Matrix_Assembly'/stamp
    out.mkdir(parents=True,exist_ok=False)
    stats={}; errors=[]; sample_qc=[]; manifests=[]; pair_rows=[]
    try:
        with source('10A') as z: pairs=rows(z,'paired_subjects.csv')
        require(len(pairs)==96 and len({r['subject_id'] for r in pairs})==96,'Pair count mismatch')
        require(all(len({r[c] for r in pairs})==96 for c in ('mrna_gsm','mirna_gsm')),'Duplicate GSM in paired table')
        require(not ({r['mrna_gsm'] for r in pairs}&{r['mirna_gsm'] for r in pairs}),'Cross-modality GSM overlap')
        subjects=[r['subject_id'] for r in pairs]
        pair_rows=[[r[c] for c in ('subject_id','mrna_gsm','mirna_gsm','mrna_title','mirna_title')] for r in pairs]
        with source('10B') as z:
            archives=rows(z,'archive_manifest.csv'); members=rows(z,'sample_file_manifest.csv')
            b=json.loads(z.read('step10b_summary.json'))
        with source('11A') as z:
            audit=rows(z,'count_table_audit.csv'); profiles=rows(z,'column_profiles.csv')
            a=json.loads(z.read('step11a_summary.json'))
        require(not b['errors'] and not a['errors'] and a['parsed_samples']==192,'Upstream QC failed')
        require(a['source_bundle_sha256']==SOURCES['10B'][2] and b['source_bundle_sha256']==SOURCES['10A'][2],'Source lineage mismatch')
        require(len(archives)==2 and {r['series'] for r in archives}==set(SERIES),'Archive manifest mismatch')
        require(len(audit)==len(members)==192 and len(profiles)==384,'Upstream row count mismatch')
        aud={(r['series'],r['tar_member']):r for r in audit}
        require(len(aud)==192,'Duplicate audited member')
        for acc,(kind,n) in SERIES.items():
            ar=next(r for r in archives if r['series']==acc)
            path=(ROOT/ar['local_path']).resolve()
            require(path.is_relative_to((ROOT/'Data'/'GSE220078'/'opaque_archives').resolve()),'Archive path outside permitted directory')
            require(path.stat().st_size==int(ar['bytes']) and sha(path)==ar['sha256'],'Archive integrity mismatch')
            require(any(r['series']==acc and r['sha256']==ar['sha256'] for r in a['archive_checks']),'Archive audit hash mismatch')
            expected={r['tar_member']:r for r in members if r['series']==acc}
            require(len(expected)==96 and {r['subject_id'] for r in expected.values()}==set(subjects),'Member/subject mismatch')
            gsm_by_subject={r['subject_id']:r[kind+'_gsm'] for r in pairs}
            require(all(r['gsm']==gsm_by_subject[r['subject_id']] for r in expected.values()),'GSM/subject mismatch')
            col={s:i for i,s in enumerate(subjects)}
            matrix=np.empty((n,96),dtype=np.int64); reference=None; seen=set(); reordered=0
            with tarfile.open(path,'r:') as t:
                for item in t:
                    if item.isdir(): continue
                    require(item.isfile() and item.name in expected and item.name not in seen,'Unexpected tar member')
                    r=expected[item.name]; old=aud[(acc,item.name)]
                    require(item.size==int(r['member_bytes']) and item.size<=LIMIT,'Member size mismatch')
                    with t.extractfile(item) as f: raw=f.read()
                    require(hashlib.sha256(raw).hexdigest()==old['member_sha256'],'Member hash mismatch')
                    require(r['gsm']==old['gsm'] and r['subject_id']==old['subject_id'],'Member lineage mismatch')
                    ids,values=parse(raw,n)
                    if reference is None: reference=ids
                    reordered+=ids!=reference
                    matrix[:,col[r['subject_id']]]=align(ids,values,reference)
                    seen.add(item.name)
            require(seen==set(expected),'Missing archive members')
            totals=matrix.sum(axis=0,dtype=np.int64); detected=(matrix>0).sum(axis=0)
            require(np.all(totals>0),'Zero total count in sample')
            feat_tot=matrix.sum(axis=1,dtype=np.int64); feat_n=(matrix>0).sum(axis=1)
            classes=[id_class(x,kind) for x in reference]
            matrix_path=out/f'{kind}_raw_counts.csv.gz'
            with gzip.open(matrix_path,'wt',encoding='utf-8',newline='') as f:
                w=csv.writer(f); w.writerow(['feature_id']+subjects)
                for ident,row in zip(reference,matrix): w.writerow([ident,*row.tolist()])
            feature_path=out/f'{kind}_feature_qc.csv'
            write(feature_path,['feature_id','identifier_class','nonzero_subjects','total_counts'],
                  ((x,c,int(k),int(v)) for x,c,k,v in zip(reference,classes,feat_n,feat_tot)))
            for i,s in enumerate(subjects):
                sample_qc.append([acc,s,gsm_by_subject[s],int(totals[i]),int(detected[i]),n-int(detected[i])])
            for p in (matrix_path,feature_path):
                manifests.append([p.name,p.stat().st_size,sha(p)])
            stats[acc]={'features':n,'subjects':96,'entries':n*96,'member_hash_matches':len(seen),
              'reordered_samples':int(reordered),'all_zero_features':int((feat_n==0).sum()),
              'identifier_classes':dict(Counter(classes)), 'library_min':int(totals.min()),
              'library_median':float(np.median(totals)),'library_max':int(totals.max()),
              'detected_features_median':float(np.median(detected))}
            print(acc,stats[acc],flush=True)
        require(sum(x['entries'] for x in stats.values())==6613536,'Total entry mismatch')
    except Exception as e:
        errors.append(str(e))
    write(out/'paired_subjects.csv',['subject_id','mrna_gsm','mirna_gsm','mrna_title','mirna_title'],pair_rows)
    write(out/'sample_count_qc.csv',['series','subject_id','gsm','library_total_all_rows','nonzero_features','zero_features'],sample_qc)
    for name in ('paired_subjects.csv','sample_count_qc.csv'):
        p=out/name; manifests.append([name,p.stat().st_size,sha(p)])
    write(out/'matrix_manifest.csv',['file','bytes','sha256'],manifests)
    passed=not errors and len(stats)==2 and len(sample_qc)==192
    summary={'step':'P2-Step11B','status':'MATRIX_ASSEMBLY_COMPLETE_REVIEW_REQUIRED' if passed else 'MATRIX_ASSEMBLY_BLOCKED',
      'sources':{k:v[2] for k,v in SOURCES.items()},'script_sha256':sha(Path(__file__)),
      'numpy_version':np.__version__,'series':stats,'errors':errors,'phase1_access':False,
      'limitations':['Raw counts only; no normalization, filtering, mapping, clinical or association analysis.',
      'Identifier classes are lexical diagnostics, not biological annotations.',
      'Library totals include every supplied row, including possible technical rows; use only for preliminary QC.']}
    (out/'step11b_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    bundle=out/'Step11B_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p!=bundle and not p.name.endswith('_raw_counts.csv.gz'): z.write(p,p.name)
    print('\n=== PHASE II / STEP 11B ===')
    print('Status:',summary['status']); print('Matrices:',len(stats),'/2 | Sample QC:',len(sample_qc),'/192')
    for e in errors: print('ERROR:',e)
    print('Upload:',bundle); print('Raw count matrices retained locally. No Phase1 access.')
    return 0 if passed else 1

if __name__=='__main__': raise SystemExit(main())
