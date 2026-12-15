#!/usr/bin/env python3
"""Step 12A: directional replication of frozen discovery edges in COVID-only GSE220078.
No Phase1 access. No external feature selection or outcome-driven tuning.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, zipfile, io, traceback, platform
import numpy as np
import pandas as pd
import scipy
from scipy.stats import rankdata, t

ROOT=Path(__file__).resolve().parents[1]
SOURCES={
 '09A':('Step09A_Paired_Patient_Resampling','20261214T193633_180561Z','72e293607b2e3d855215bf357e4e1a97d3860f2a084fe2a62abe978c0c40109e'),
 '10A':('Step10A_External_Cohort_Metadata_Audit','20261214T195840_121344Z','59fdf630882aeac92b1922d0b1a23eb74364e98e06d25d7674456ca7b96a2f9f'),
 '11D':('Step11D_External_Filtering_Normalization','20261214T202209_893948Z','7b6c3f0e455681174a86ed1439efe4f9337cc1b5982958a31307a623ab83e77f')}
POLICY={
 'primary':'96 paired COVID-only subjects; partial Spearman adjusting for sex and log10 library totals of both modalities; intercept included',
 'sensitivity_depth':'81 previously specified retained subjects; same covariates; only pre-eligible edges',
 'sensitivity_ICU':'96 subjects; primary model plus ICU status; conditional sensitivity, not causal interpretation',
 'sensitivity_unadjusted':'96 subjects; ordinary Spearman, descriptive comparison',
 'direction':'frozen full_rho sign from exact Step09A replay of Phase1 disease-adjusted discovery association; never chosen using external effects',
 'hypothesis':'one-sided t approximation: H1 external partial correlation has prespecified discovery direction; df=n-rank(design)-1',
 'testing_family':'all 8968 primary eligible frozen edges; nonestimable pairs p=1; BH q<=0.05, report BY q<=0.05 as arbitrary-dependence sensitivity; same correction separately for each sensitivity analysis',
 'sensitivity_family':'8965 depth-eligible edges; ICU and unadjusted 8968 edges; no newly eligible edges; no combining p-values or using sensitivity to rescue primary failure',
 'effect_reporting':'all correlations and directional p/q; report same-direction q<=0.05, and separately same-direction q<=0.05 with |rho|>=0.30; effect cutoff is descriptive, not a test of rho>=0.30',
 'high_confidence_subset':'Step09A same-sign selection frequency >=0.80; summarize using full-family adjusted p-values, no new multiplicity family',
 'limitations':['Discovery adjusted COVID/healthy mixture versus external COVID-only association: related but different estimands, not exact case-control replication.', 'Covariates sex and library depth are technical/demographic adjustments, not sufficient to eliminate confounding. ICU adjustment can condition on downstream variables and is sensitivity only.', 'Partial Spearman t p-values are approximate, particularly with ties and compositional measurements; BH depends on dependence structure; BY provides a more conservative multiplicity sensitivity.', 'Edges share nodes and subjects; no naive binomial or independent-edge global significance tests.', 'No clinical efficacy, causality, or new DE claims; absence of significance does not establish absence of effect.']}
KEY=['mRNA_id','miRNA_id']

def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()
def dump(p,x): p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')
def source(k):
    stage,run,digest=SOURCES[k]; p=ROOT/'Results'/stage/run/f'Step{k}_review_bundle.zip'
    require(sha(p)==digest,'Bundle hash mismatch: '+k)
    z=zipfile.ZipFile(p); require(z.testzip() is None,'ZIP CRC error: '+k)
    return p,z
def csvz(z,n): return pd.read_csv(io.BytesIO(z.read(n)),dtype=str,keep_default_na=False)
def bh(p,by=False):
    p=np.asarray(p,float); require(p.ndim==1 and len(p)>0 and np.isfinite(p).all() and ((p>=0)&(p<=1)).all(),'Invalid p values')
    n=len(p); ix=np.argsort(p,kind='stable'); c=np.sum(1/np.arange(1,n+1)) if by else 1.
    out=np.empty(n); out[ix]=np.minimum(1,np.minimum.accumulate((p[ix]*n*c/np.arange(1,n+1))[::-1])[::-1]); return out

def clinical(z,pairs):
    records=json.loads(z.read('sample_metadata.json')); lookup={}
    for r in records:
        if r['series'] not in ['GSE220076','GSE220077']: continue
        k=(r['series'],r['gsm']); require(k not in lookup,'Duplicate metadata accession')
        ch={}
        for item in r['metadata']['!Sample_characteristics_ch1']:
            a,b=item.split(':',1); require(a.strip().lower() not in ch,'Duplicate characteristic')
            ch[a.strip().lower()]=b.strip()
        require(ch.get('sex') in ['Male','Female'] and ch.get('outcome') in ['ICU','NO ICU'],'Unrecognized sex or ICU label')
        require(ch.get('disease state')=='COVID-19' and ch.get('visit')=='T1' and ch.get('tissue')=='Blood','Cohort mismatch')
        lookup[k]=(ch['sex'],ch['outcome'])
    require(len(lookup)==192,'Expected 192 metadata records')
    sex=[];icu=[]
    for r in pairs.itertuples(index=False):
        a=lookup['GSE220076',r.mrna_gsm]; b=lookup['GSE220077',r.mirna_gsm]; require(a==b,'Paired metadata mismatch')
        sex.append(int(a[0]=='Male')); icu.append(int(a[1]=='ICU'))
    require(sum(sex)==61 and sum(icu)==31,'Historical clinical total mismatch')
    return np.array(sex),np.array(icu)

def design(samples,mode):
    cols=[np.ones(len(samples))]; names=['intercept']
    if mode!='unadjusted':
        cols.append(samples.sex_male.to_numpy(float)); names.append('sex_male')
        for k in ['mrna','mirna']:
            v=np.log10(samples[k+'_library_total'].to_numpy(float)); require(np.isfinite(v).all() and np.std(v)>0,'Invalid library totals')
            cols.append((v-v.mean())/v.std()); names.append('log10_'+k+'_library_total_standardized')
        if mode=='icu': cols.append(samples.icu.to_numpy(float)); names.append('icu')
    d=np.column_stack(cols); require(np.linalg.matrix_rank(d)==d.shape[1],'Rank-deficient design')
    require(len(d)>d.shape[1]+1,'Insufficient residual degrees of freedom')
    return d,names

def residual_ranks(x,d):
    require(x.ndim==2 and x.shape[1]==d.shape[0] and np.isfinite(x).all(),'Invalid expression matrix')
    r=rankdata(x,axis=1,method='average'); q,_=np.linalg.qr(d,mode='reduced'); r=r-(r@q)@q.T
    norm=np.linalg.norm(r,axis=1); valid=norm>1e-8
    return np.divide(r,norm[:,None],out=np.zeros_like(r),where=valid[:,None]),valid

def assoc(x,y,d,ii,jj,sign):
    a,va=residual_ranks(x,d); b,vb=residual_ranks(y,d)
    valid=va[ii]&vb[jj]; rho=np.clip(np.einsum('ij,ij->i',a[ii],b[jj]),-1,1); rho[~valid]=0
    df=len(d)-d.shape[1]-1
    signed=rho*sign
    with np.errstate(divide='ignore',invalid='ignore'):
        stat=signed*np.sqrt(df/np.maximum(1-rho*rho,np.finfo(float).tiny))
    p=t.sf(stat,df); p[~valid]=1
    return rho,p,valid,df

def load_matrix(base,manifest,kind,role,subjects,ids):
    n=f'{kind}_{role}_log2cpm.csv.gz'; p=base/n; r=manifest.loc[n]
    require(p.stat().st_size==int(r['bytes']) and sha(p)==r.sha256,'Matrix hash mismatch: '+n)
    d=pd.read_csv(p,dtype={'discovery_id':str},keep_default_na=False)
    require(d.columns.tolist()==['discovery_id']+subjects,'Subject ordering mismatch: '+n)
    require(d.discovery_id.is_unique and set(d.discovery_id)==set(ids),'Feature eligibility mismatch: '+n)
    a=d[subjects].to_numpy(float); require(np.isfinite(a).all() and (a>=0).all(),'Invalid normalized values')
    return d.discovery_id.tolist(),a

def summarize(d):
    n=len(d); v=d.estimable.astype(bool); same=d.same_direction.astype(bool); hit=d.replicated_bh.astype(bool)
    return {'eligible':n,'estimable':int(v.sum()),'same_direction':int(same.sum()),'same_direction_fraction_estimable':float(same.sum()/v.sum()) if v.any() else None,'replicated_BH':int(hit.sum()),'replicated_BY':int(d.replicated_by.sum()),'replicated_BH_abs_rho_ge_0_30':int(d.replicated_bh_effect_ge_030.sum()),'median_direction_aligned_rho':float((d.loc[v,'external_rho']*np.sign(d.loc[v,'full_rho'])).median()) if v.any() else None}

def main():
    require(ROOT.name.lower()=='phase2','Place script in phase2/Scripts')
    out=ROOT/'Results'/'Step12A_External_Association_Replication'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out.mkdir(parents=True,exist_ok=False)
    s={'step':'P2-Step12A','status':'BLOCKED_OR_ERROR','sources':{k:v[2] for k,v in SOURCES.items()},'script_sha256':sha(Path(__file__)),'versions':{'python':platform.python_version(),'numpy':np.__version__,'pandas':pd.__version__,'scipy':scipy.__version__},'phase1_access':False,'errors':[]}
    dump(out/'frozen_replication_policy.json',POLICY)
    try:
        _,z9=source('09A'); _,z10=source('10A'); p11,z11=source('11D')
        with z9,z10,z11:
            ss=json.loads(z11.read('step11d_summary.json')); require(ss['status']=='FILTERING_NORMALIZATION_COMPLETE_REVIEW_REQUIRED' and not ss['errors'],'Preprocessing not ready')
            replay=json.loads(z9.read('full_data_replay.json')); require(replay['candidate_symmetric_difference']==0 and replay['max_stable_rho_error']<1e-8,'Discovery replay mismatch')
            manifest=csvz(z11,'preprocessing_manifest.csv').set_index('file'); require(manifest.index.is_unique,'Duplicate manifest')
            for name,r in manifest.iterrows():
                if name in z11.namelist():
                    b=z11.read(name); require(len(b)==int(r['bytes']) and hashlib.sha256(b).hexdigest()==r.sha256,'Manifest mismatch: '+name)
            samples=csvz(z11,'paired_sample_eligibility.csv'); require(len(samples)==96 and all(samples[k].is_unique for k in ['subject_id','mrna_gsm','mirna_gsm']),'Sample identity mismatch')
            p10=csvz(z10,'paired_subjects.csv'); require(samples[p10.columns].equals(p10),'Upstream pair alignment mismatch')
            for k in ['mrna','mirna']: samples[k+'_library_total']=samples[k+'_library_total'].astype('int64'); require((samples[k+'_library_total']>0).all(),'Nonpositive depth')
            samples['sex_male'],samples['icu']=clinical(z10,samples)
            mask=samples.sensitivity_include=='1'; require(mask.sum()==81 and (samples.primary_include=='1').all(),'Cohort eligibility mismatch')
            require(np.array_equal(mask.to_numpy(),(samples.mirna_library_total>=1000000).to_numpy()),'Depth threshold mismatch')
            samples.to_csv(out/'replication_sample_design.csv',index=False)
            edges=csvz(z11,'stable_edge_eligibility.csv'); ref=csvz(z9,'stable_edge_resampling.csv')
            require(len(edges)==len(ref)==11531 and not edges.duplicated(KEY).any() and not ref.duplicated(KEY).any(),'Discovery edge identity mismatch')
            e=edges.merge(ref,on=KEY,how='inner',validate='one_to_one'); require(len(e)==11531,'Edge alignment mismatch')
            for k in ['full_rho','same_sign_selected_frequency','selected_frequency','sign_agreement_frequency']: e[k]=e[k].astype(float)
            require(np.isfinite(e.full_rho).all() and (e.full_rho.abs()>=.30-1e-10).all() and (e.full_rho.abs()<=1).all(),'Discovery effect mismatch')
            require((e.primary_eligible=='1').sum()==8968 and (e.sensitivity_eligible=='1').sum()==8965,'Frozen family mismatch')
            require(not ((e.sensitivity_eligible=='1')&(e.primary_eligible!='1')).any(),'Sensitivity family not nested')
            matrices={}; features={}
            for role,sm in [('primary',samples),('sensitivity',samples[mask])]:
                for kind,n in [('mrna',6972 if role=='primary' else 6965),('mirna',32)]:
                    f=csvz(z11,kind+'_feature_eligibility.csv'); ids=f.loc[f[role+'_eligible']=='1','discovery_id'].tolist(); require(len(ids)==n and len(set(ids))==n,'Feature count mismatch')
                    fi,a=load_matrix(p11.parent,manifest,kind,role,sm.subject_id.tolist(),ids); matrices[role,kind]=a; features[role,kind]={v:i for i,v in enumerate(fi)}
            # Exact subject-subset consistency of normalized expression for common features.
            for kind in ['mrna','mirna']:
                ip=features['primary',kind]; isens=features['sensitivity',kind]; ordered=sorted(isens,key=isens.get)
                require(np.allclose(matrices['primary',kind][[ip[x] for x in ordered]][:,mask.to_numpy()],matrices['sensitivity',kind],rtol=0,atol=1e-12),'Normalized sensitivity matrix mismatch')
            results={}; metrics={}; design_info={}
            for label,role,mode in [('primary','primary','primary'),('depth_sensitivity','sensitivity','primary'),('icu_sensitivity','primary','icu'),('unadjusted_sensitivity','primary','unadjusted')]:
                sm=samples if role=='primary' else samples[mask]; d,names=design(sm,mode)
                tab=e[e[role+'_eligible']=='1'].copy(); ii=tab.mRNA_id.map(features[role,'mrna']); jj=tab.miRNA_id.map(features[role,'mirna']); require(ii.notna().all() and jj.notna().all(),'Eligible edge missing expression')
                sign=np.sign(tab.full_rho.to_numpy()); rho,p,valid,df=assoc(matrices[role,'mrna'],matrices[role,'mirna'],d,ii.to_numpy(int),jj.to_numpy(int),sign)
                q=bh(p); qby=bh(p,True); same=valid&(rho*sign>0); hit=same&(q<=.05)
                tab['external_rho']=np.where(valid,rho,np.nan); tab['estimable']=valid.astype(int); tab['same_direction']=same.astype(int); tab['directional_p']=p; tab['BH_q']=q; tab['BY_q']=qby
                tab['replicated_bh']=hit.astype(int); tab['replicated_by']=(same&(qby<=.05)).astype(int); tab['replicated_bh_effect_ge_030']=(hit&(np.abs(rho)>=.30)).astype(int)
                tab.to_csv(out/(label+'_edge_results.csv'),index=False); results[label]=tab
                metrics[label]=summarize(tab); metrics[label]['high_confidence_subset']=summarize(tab[tab.same_sign_selected_frequency>=.8]); design_info[label]={'n':len(sm),'df':df,'columns':names,'male':int(sm.sex_male.sum()),'icu':int(sm.icu.sum())}
                print(label,metrics[label],flush=True)
            prim=results['primary']; compare=prim[KEY+['full_rho','replicated_bh','external_rho']].rename(columns={'replicated_bh':'primary_replicated_bh','external_rho':'primary_external_rho'})
            for label in ['depth_sensitivity','icu_sensitivity','unadjusted_sensitivity']:
                tab=results[label][KEY+['replicated_bh','external_rho']].rename(columns={'replicated_bh':label+'_replicated_bh','external_rho':label+'_external_rho'}); compare=compare.merge(tab,on=KEY,how='left',validate='one_to_one')
            compare.to_csv(out/'replication_sensitivity_comparison.csv',index=False)
            per=[]
            for label,tab in results.items():
                for mid,g in tab.groupby('miRNA_id',sort=True): per.append({'model':label,'miRNA_id':mid,**summarize(g)})
            pd.DataFrame(per).to_csv(out/'per_mirna_replication_summary.csv',index=False)
            overlap={label:int(((compare.primary_replicated_bh==1)&(compare[label+'_replicated_bh']==1)).sum()) for label in ['depth_sensitivity','icu_sensitivity','unadjusted_sensitivity']}
            s.update(status='EXTERNAL_REPLICATION_COMPLETE_REVIEW_REQUIRED',models=metrics,design=design_info,primary_replication_overlap=overlap)
    except Exception as exc:
        s['errors'].append(str(exc)); (out/'error_traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
    dump(out/'step12a_summary.json',s)
    pd.DataFrame([{'file':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/'output_manifest.csv',index=False)
    bundle=out/'Step12A_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p!=bundle:z.write(p,p.name)
    print('\n=== PHASE II / STEP 12A ==='); print('Status:',s['status']); print('Primary:',s.get('models',{}).get('primary')); print('Sensitivity overlap:',s.get('primary_replication_overlap'))
    for err in s['errors']: print('Error:',err)
    print('Upload:',bundle); print('COVID-only association transport; no case-control DE replication or Phase1 writes.')
    return int(bool(s['errors']))
if __name__=='__main__': raise SystemExit(main())
