"""P2 Step11D: freeze count-only eligibility, paired log2 CPM, and depth sensitivity.
No association tests, no Phase1 access. Primary all 96; sensitivity 81.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, zipfile, io, traceback, math
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
SOURCES={
 '11B':('Step11B_External_Count_Matrix_Assembly','20261214T200936_971058Z','ab34aa2a4d2e8e87c7fb08b99777e6a12e343edd247bdd15b15ec32e7de3aa6d'),
 '11C':('Step11C_External_Identifier_Harmonization','20261214T201610_666997Z','3de824e3ad64dc3398d4df2f21b754bc4271c1eb83f776bc5c97779b0393ae7f')}
POLICY={'primary_n':96,'sensitivity_n':81,'low_mirna_depth_total_lt':1000000,
 'feature_min_raw_count':10,'feature_min_cpm':1.0,'feature_min_subject_fraction':0.20,
 'transform':'log2(1 + count * 1e6 / total supplied counts for sample and modality)',
 'primary_feature_selection':'mapped features passing simultaneous count and CPM thresholds in >= ceil(0.20*n) primary subjects, with nonconstant normalized expression',
 'sensitivity_feature_selection':'primary eligible features also passing same thresholds and nonconstant check in 81 retained subjects; no newly eligible features',
 'primary_samples':'all 96 pairs; low-depth indicator retained; no outcome-based exclusion',
 'sensitivity_samples':'exclude 15 previously flagged miRNA libraries from both modalities',
 'limitations':['CPM is compositional and does not correct library composition; all supplied rows used in denominator, including novel miRNA rows.',
 'Low-depth threshold is a sensitivity decision, not a validated exclusion rule. Primary cohort is not selected by depth.',
 'Feature filtering is independent of observed cross-modal associations and clinical outcomes.',
 'No cross-modal associations, disease contrasts, or clinical models tested in this step.']}
def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p):
    q=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): q.update(chunk)
    return q.hexdigest()
def source(k):
    stage,run,digest=SOURCES[k]
    p=ROOT/'Results'/stage/run/f'Step{k}_review_bundle.zip'
    require(sha(p)==digest,f'Step {k} bundle hash mismatch')
    z=zipfile.ZipFile(p); require(z.testzip() is None,f'Step {k} ZIP CRC error')
    return p,z
def csvz(z,name):
    return pd.read_csv(io.BytesIO(z.read(name)),dtype=str,keep_default_na=False)
def dump(p,obj): p.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
def normalize(counts,totals):
    require(counts.ndim==2 and totals.shape==(counts.shape[1],),'Shape mismatch')
    require(np.all(counts>=0) and np.all(totals>0),'Invalid counts/library totals')
    cpm=counts.astype(np.float64)*1e6/totals
    return cpm,np.log2(1+cpm)
def eligible(counts,cpm,logcpm,mask):
    n=int(mask.sum()); require(n>1,'Insufficient subjects')
    detected=((counts[:,mask]>=POLICY['feature_min_raw_count']) & (cpm[:,mask]>=POLICY['feature_min_cpm'])).sum(axis=1)
    varying=np.ptp(logcpm[:,mask],axis=1)>1e-12
    return detected,varying,(detected>=math.ceil(n*POLICY['feature_min_subject_fraction'])) & varying
def load_matrix(path,subjects,n):
    # Header is a frozen subject order, not a positionally assumed alignment.
    df=pd.read_csv(path,compression='gzip',dtype={'feature_id':str},keep_default_na=False)
    require(df.columns.tolist()==['feature_id']+subjects,'Count matrix header/order mismatch')
    require(len(df)==n and df.feature_id.is_unique,'Matrix feature mismatch')
    a=df[subjects].to_numpy()
    require(np.issubdtype(a.dtype,np.integer) and np.all(a>=0),'Counts must be nonnegative integers')
    require(np.max(a)<=10**12,'Counts exceed safe range')
    return df.feature_id.tolist(),a.astype(np.int64,copy=False)
def process_kind(kind,ids,counts,mapping,featqc,sampleqc,subjects,mask,out):
    require(len(ids)==len(featqc) and set(ids)==set(featqc.feature_id),'Feature QC ID mismatch')
    fq=featqc.set_index('feature_id').loc[ids]
    require(np.array_equal(counts.sum(axis=1),fq.total_counts.astype('int64').to_numpy()),'Feature count totals mismatch')
    require(np.array_equal((counts>0).sum(axis=1),fq.nonzero_subjects.astype('int64').to_numpy()),'Feature detection counts mismatch')
    totals=counts.sum(axis=0)
    sq=sampleqc.set_index('subject_id').loc[subjects]
    require(np.array_equal(totals,sq.library_total_all_rows.astype('int64').to_numpy()),'Sample totals mismatch')
    require(np.array_equal((counts>0).sum(axis=0),sq.nonzero_features.astype('int64').to_numpy()),'Sample feature counts mismatch')
    mm=mapping[mapping.status=='mapped'].copy()
    require(mapping.discovery_id.is_unique and mm.external_id.is_unique,'Mapping is not one-to-one')
    idx={x:i for i,x in enumerate(ids)}
    arr=counts[[idx[x] for x in mm.external_id]]
    require(np.array_equal((arr>0).sum(axis=1),mm.external_nonzero_subjects.astype('int64').to_numpy()),'Mapping detection counts mismatch')
    cpm,logcpm=normalize(arr,totals)
    p=np.ones(len(subjects),dtype=bool)
    n1,v1,e1=eligible(arr,cpm,logcpm,p)
    n2,v2,e2=eligible(arr,cpm,logcpm,mask)
    e2=e1&e2
    mm['primary_threshold_subjects']=n1
    mm['primary_nonconstant']=v1.astype(int)
    mm['primary_eligible']=e1.astype(int)
    mm['sensitivity_threshold_subjects']=n2
    mm['sensitivity_nonconstant']=v2.astype(int)
    mm['sensitivity_eligible']=e2.astype(int)
    mm.to_csv(out/f'{kind}_feature_eligibility.csv',index=False)
    for name,keep,sm in [('primary',e1,p),('sensitivity',e2,mask)]:
        table=pd.DataFrame(logcpm[keep][:,sm],columns=np.asarray(subjects)[sm])
        table.insert(0,'discovery_id',mm.discovery_id.to_numpy()[keep])
        table.to_csv(out/f'{kind}_{name}_log2cpm.csv.gz',index=False,compression='gzip',float_format='%.17g')
    return mm,{'mapped':len(mm),'primary_eligible':int(e1.sum()),'sensitivity_eligible':int(e2.sum()),
      'primary_excluded':int((~e1).sum()),'sensitivity_lost_from_primary':int((e1&~e2).sum())}
def main():
    require(ROOT.name.lower()=='phase2','Place script in phase2/Scripts')
    out=ROOT/'Results'/'Step11D_External_Filtering_Normalization'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    out.mkdir(parents=True,exist_ok=False)
    summary={'step':'P2-Step11D','status':'BLOCKED_OR_ERROR','sources':{k:v[2] for k,v in SOURCES.items()},'script_sha256':sha(Path(__file__)),'numpy_version':np.__version__,'pandas_version':pd.__version__,'phase1_access':False,'errors':[]}
    dump(out/'frozen_preprocessing_policy.json',POLICY)
    try:
        bp,b=source('11B'); cp,c=source('11C')
        with b,c:
            bs=json.loads(b.read('step11b_summary.json')); cs=json.loads(c.read('step11c_summary.json'))
            require(bs['status']=='MATRIX_ASSEMBLY_COMPLETE_REVIEW_REQUIRED' and not bs['errors'],'11B not complete')
            require(cs['status']=='IDENTIFIER_AUDIT_COMPLETE_REVIEW_REQUIRED' and cs['sources']['11B']==SOURCES['11B'][2],'11C not complete or lineage mismatch')
            # Recheck the frozen official HGNC file on disk without re-downloading.
            hp=cp.parent/'hgnc_official_snapshot.txt'
            require(sha(hp)==cs['official_hgnc']['sha256'],'Official HGNC snapshot hash mismatch')
            manifest=csvz(b,'matrix_manifest.csv')
            expected={'mrna_raw_counts.csv.gz','mirna_raw_counts.csv.gz','mrna_feature_qc.csv','mirna_feature_qc.csv','sample_count_qc.csv','paired_subjects.csv'}
            require(len(manifest)==6 and set(manifest.file)==expected,'Matrix manifest mismatch')
            for r in manifest.itertuples(index=False):
                p=bp.parent/r.file
                require(p.stat().st_size==int(r.bytes) and sha(p)==r.sha256,'Local matrix/QC hash mismatch: '+r.file)
                if r.file in b.namelist(): require(hashlib.sha256(b.read(r.file)).hexdigest()==r.sha256,'Bundled QC hash mismatch')
            pairs=csvz(b,'paired_subjects.csv'); subjects=pairs.subject_id.tolist()
            require(len(subjects)==len(set(subjects))==96,'Pair IDs not unique or wrong size')
            sq=csvz(b,'sample_count_qc.csv')
            require(len(sq)==192 and not sq.duplicated(['series','subject_id']).any(),'Sample QC duplicates or size mismatch')
            mir=sq[sq.series=='GSE220077'].set_index('subject_id').loc[subjects]
            low=mir.library_total_all_rows.astype('int64').to_numpy()<POLICY['low_mirna_depth_total_lt']
            flags=csvz(c,'mirna_low_depth_review_flags.csv')
            require(int(low.sum())==15 and set(np.asarray(subjects)[low])==set(flags.subject_id),'Low-depth flags mismatch')
            mask=~low
            require(int(mask.sum())==81,'Sensitivity sample size mismatch')
            pairs['mirna_low_depth_flag']=low.astype(int); pairs['primary_include']=1; pairs['sensitivity_include']=mask.astype(int)
            for k,acc in [('mrna','GSE220076'),('mirna','GSE220077')]:
                qs=sq[sq.series==acc].set_index('subject_id').loc[subjects]
                require(qs.gsm.tolist()==pairs[k+'_gsm'].tolist(),'GSM alignment mismatch')
                pairs[k+'_library_total']=qs.library_total_all_rows.astype('int64').to_numpy()
                pairs[k+'_detected_features']=qs.nonzero_features.astype('int64').to_numpy()
            pairs.to_csv(out/'paired_sample_eligibility.csv',index=False)
            maps={}; stats={}
            for kind,acc,n in [('mrna','GSE220076',65988),('mirna','GSE220077',2903)]:
                ids,counts=load_matrix(bp.parent/f'{kind}_raw_counts.csv.gz',subjects,n)
                maps[kind],stats[kind]=process_kind(kind,ids,counts,csvz(c,f'{kind}_identifier_mapping.csv'),csvz(b,f'{kind}_feature_qc.csv'),sq[sq.series==acc],subjects,mask,out)
                print(kind,stats[kind],flush=True)
            edges=csvz(c,'stable_edge_mapping.csv')
            require(len(edges)==11531 and not edges.duplicated(['mRNA_id','miRNA_id']).any(),'Stable edge list mismatch')
            for kind,col,ext in [('mrna','mRNA_id','external_mrna'),('mirna','miRNA_id','external_mirna')]:
                mm=maps[kind].set_index('discovery_id')
                require(edges[col].map(mm.external_id).fillna('').equals(edges[ext]),'Edge mapping mismatch: '+kind)
                for role in ['primary','sensitivity']:
                    edges[kind+'_'+role+'_eligible']=edges[col].map(mm[role+'_eligible']).fillna(0).astype(int)
            for role in ['primary','sensitivity']:
                edges[role+'_eligible']=edges['mrna_'+role+'_eligible']*edges['mirna_'+role+'_eligible']
            require(int(edges.both_mapped.astype(int).sum())==10122 and int(edges.both_detected.astype(int).sum())==9964,'Upstream mapping totals mismatch')
            require((edges.sensitivity_eligible<=edges.primary_eligible).all() and (edges.primary_eligible<=edges.both_detected.astype(int)).all(),'Eligibility containment error')
            edges.to_csv(out/'stable_edge_eligibility.csv',index=False)
            summary.update(status='FILTERING_NORMALIZATION_COMPLETE_REVIEW_REQUIRED',samples={'primary':96,'sensitivity':81,'low_depth_flags':15},features=stats,
                stable_edges={'total':11531,'mapped':10122,'detected':9964,'primary_eligible':int(edges.primary_eligible.sum()),'sensitivity_eligible':int(edges.sensitivity_eligible.sum())})
    except Exception as exc:
        summary['errors'].append(str(exc)); (out/'error_traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
    manifest=[]
    for p in sorted(out.iterdir()):
        if p.is_file(): manifest.append({'file':p.name,'bytes':p.stat().st_size,'sha256':sha(p)})
    pd.DataFrame(manifest).to_csv(out/'preprocessing_manifest.csv',index=False)
    dump(out/'step11d_summary.json',summary)
    bundle=out/'Step11D_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p!=bundle and not p.name.endswith('_log2cpm.csv.gz'): z.write(p,p.name)
    print('\n=== PHASE II / STEP 11D ===')
    print('Status:',summary['status'])
    print('Samples:',summary.get('samples'))
    print('Stable edges:',summary.get('stable_edges'))
    for e in summary['errors']: print('Error:',e)
    print('Upload:',bundle)
    print('Normalized matrices retained locally. No association tests or Phase1 access.')
    return int(bool(summary['errors']))
if __name__=='__main__': raise SystemExit(main())
