#!/usr/bin/env python3
"""Exploratory disease-context contrast on frozen discovery modules; read-only Phase1."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['MKL_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
import csv, gzip, hashlib, json, zipfile, traceback, platform, io
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
import numpy as np
import pandas as pd
from scipy.stats import rankdata

FILES = {'D4_FROZEN_ANALYSIS_COHORT_72.csv': ('GSE243219_NEW_PROJECT/04_NORMALIZATION/D4_DE_INPUT_BUNDLE_FREEZE_20260905_094110/D4_FROZEN_ANALYSIS_COHORT_72.csv', 'e7494dcafa6826759d391a137017fc4e0ac0f9288cfbc4457626f5e92a0e6f37'), 'D6B_MRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz': ('GSE243219_NEW_PROJECT/05_DIFFERENTIAL_EXPRESSION/D6B_SELECTION_FREEZE_20260905_103809/D6B_MRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz', '2b2b9a84da2e148938b53567150b885b55d7b61826def943b46b5e7036729eba'), 'D6B_MIRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz': ('GSE243219_NEW_PROJECT/05_DIFFERENTIAL_EXPRESSION/D6B_SELECTION_FREEZE_20260905_103809/D6B_MIRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz', 'ee0b3058c9533bdba675265cf652de66baab433f8a9109fdaa6ec898369dacc7'), 'D3B_MRNA_TMM_NORMALIZED_CPM_15083x72.csv.gz': ('GSE243219_NEW_PROJECT/03_QC_AND_FILTERING/D3B_FILTER_TMM_SAMPLE_QC_20260905_092809/D3B_MRNA_TMM_NORMALIZED_CPM_15083x72.csv.gz', 'eb3e349b3a2ec98b78ad432afac465647f2b6a638a885af0ca1cc635caf9a4b6'), 'D3B_MIRNA_TMM_NORMALIZED_CPM_428x72.csv.gz': ('GSE243219_NEW_PROJECT/03_QC_AND_FILTERING/D3B_FILTER_TMM_SAMPLE_QC_20260905_092809/D3B_MIRNA_TMM_NORMALIZED_CPM_428x72.csv.gz', '9f949d8a177d6079b04c305e9194054764d6fc37e4b16a2277e6557d6d87e41d'), 'D7A_FULL_DATA_ASSOCIATION_CANDIDATES.csv.gz': ('GSE243219_NEW_PROJECT/06_ASSOCIATION_AND_STABILITY/D7A_PRIMARY_ASSOCIATION_EXECUTION_20260905_105352/D7A_FULL_DATA_ASSOCIATION_CANDIDATES.csv.gz', 'c889168aa5a4e7567ff90026f90739b9a3800f35b299c57d6d8d05baf88fb17d'), 'D7C_FROZEN_STABLE_ASSOCIATION_EDGES.csv.gz': ('GSE243219_NEW_PROJECT/06_ASSOCIATION_AND_STABILITY/D7C_ASSOCIATION_STABILITY_AUDIT_EDGE_FREEZE_20260905_145214/D7C_FROZEN_STABLE_ASSOCIATION_EDGES.csv.gz', 'cb345218832e5318da8abbe4a46856c5afe0cd3e4ec7599130a7a6abc193b9e8')}
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()
def dump(p,x):
    p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding="utf-8")
def group(s):
    k="".join(c for c in s.upper() if c.isalnum())
    for name,aliases in {"COVID19":{"COV","COVID","COVID19","C"},"HEALTHY":{"H","HEALTHY","HEALTHYCONTROL","HEALTHYCONTROLS","CONTROL"},"SEPSIS":{"P","SEPSIS","BACTERIALSEPSIS"}}.items():
        if k in aliases:return name
    raise ValueError("Unexpected disease label: "+s)
def matrix(p,cohort,features,modality,expected_n):
    # Explicit identifier mapping, not positional matching or fuzzy gene matching.
    with gzip.open(p,"rt",encoding="utf-8-sig",newline="") as f:
        header=next(csv.reader(f))
    if len(set(header[1:]))!=len(header)-1:raise ValueError("Duplicate column IDs")
    d=pd.read_csv(p,dtype={header[0]:str},keep_default_na=False)
    if d.shape!=(expected_n,73):raise ValueError(f"{modality} unexpected matrix shape {d.shape}")
    d=d.set_index(d.columns[0]); d.index=d.index.astype(str)
    if not d.index.is_unique or not set(features)<=set(d.index):raise ValueError("Feature alignment failed: "+modality)
    maps=[cohort["subject_id"].tolist(),cohort["mRNA_gsm" if modality=="MRNA" else "miRNA_gsm"].tolist()]
    matching=[x for x in maps if len(set(x))==72 and set(x)==set(d.columns)]
    if not matching or any(x!=matching[0] for x in matching):raise ValueError("Sample identity alignment failed: "+modality)
    a=d.loc[features,matching[0]].to_numpy(dtype=float)
    if not np.isfinite(a).all() or (a<0).any():raise ValueError("Invalid CPM")
    return a
def residual_ranks(x,g):
    r=rankdata(x,axis=1,method="average")
    for v in (0,1):
        sel=g==v
        if not sel.any():raise ValueError("Empty stratum")
        r[:,sel]-=r[:,sel].mean(axis=1,keepdims=True)
    norm=np.linalg.norm(r,axis=1)
    return np.divide(r,norm[:,None],out=np.zeros_like(r),where=norm[:,None]>1e-12),norm>1e-12
SOURCES={
 '13A':('Step13A_Frozen_Community_Replication','20261214T203428_688583Z','adc0278927a68c35673b0e490ebcee47fa3d9f4e2d61b3314d128bd2af47a69a'),
 '14A':('Step14A_Module_ICU_Association','20261214T204212_593223Z','5fd63d22754f05b8886db05cb9b1e5f26a72b1b5948cd1f22b50d466378f4877')}
GROUPS=['COVID19','SEPSIS','HEALTHY']
SEEDS=list(range(142000,142200))
POLICY={
 'timing':'Exploratory analysis specified after Step14A; discovery cohort reused. No claim of independent disease specificity.',
 'edge_family':'All 11531 frozen stable discovery edges; fixed discovery signs, all 38 fixed module definitions, regardless of external replication or ICU results.',
 'score':'Within each disease group, ordinary Spearman correlation on within-group ranks, aligned to original discovery sign. Compare same estimable edges across groups. Module statistic averages edges within miRNA then equally across represented miRNAs.',
 'contrasts':['COVID19 minus SEPSIS','COVID19 minus HEALTHY'],
 'sensitivity':'200 paired-assay, equal-size draws without replacement: 15 COVID, 15 sepsis, all 15 healthy. Use common estimable edges per draw. Report median and 2.5/97.5 percentiles as descriptive draw ranges, not confidence intervals.',
 'limitations':['Discovery feature/edge selection and partitions used COVID and healthy data. Group contrasts are conditional descriptive analyses, not valid confirmatory tests of disease specificity.','No disease-group exchangeability assumed; no permutation p-values, no causal or clinical claims.','Small groups, ties, unknown clinical and technical covariates, and variable estimable-edge coverage limit interpretation.','No Phase1 writes.']}

def require(ok,msg):
 if not ok: raise ValueError(msg)

def read_bundle(root,k):
 stage,run,digest=SOURCES[k];p=root/'Results'/stage/run/f'Step{k}_review_bundle.zip'
 require(sha(p)==digest,'Upstream bundle hash mismatch: '+k)
 with zipfile.ZipFile(p) as z:
  require(z.testzip() is None,'ZIP CRC failure: '+k)
  if k=='13A':return pd.read_csv(io.BytesIO(z.read('frozen_membership.csv')),dtype={'node':str,'community':str},keep_default_na=False)
  return json.loads(z.read('step14a_summary.json'))

def edge_rho(x,y,ii,jj):
 def normrank(a):
  r=rankdata(a,axis=1,method='average');r-=r.mean(axis=1,keepdims=True)
  n=np.linalg.norm(r,axis=1);v=n>1e-12
  return np.divide(r,n[:,None],out=np.zeros_like(r),where=v[:,None]),v
 a,va=normrank(x);b,vb=normrank(y)
 return np.clip(np.einsum('ij,ij->i',a[ii],b[jj]),-1,1),va[ii]&vb[jj]

def module_index(mem,edges):
 require(not mem.duplicated(['method','run','node']).any(),'Duplicate membership')
 genes=set(edges.mRNA_id);mirs=set(edges.miRNA_id)
 require(genes.isdisjoint(mirs),'Overlapping modalities')
 out=[]
 for (method,run),d in mem.groupby(['method','run'],sort=True):
  require(set(d.node)==genes|mirs,'Node universe mismatch')
  require(set(d.loc[d.modality=='mRNA','node'])==genes and set(d.loc[d.modality=='miRNA','node'])==mirs,'Modality mismatch')
  p=dict(zip(d.node,d.community));aa=edges.mRNA_id.map(p).to_numpy();bb=edges.miRNA_id.map(p).to_numpy()
  for c in sorted(set(p.values())):
   idx=np.flatnonzero((aa==c)&(bb==c));_,mi=np.unique(edges.miRNA_id.to_numpy()[idx],return_inverse=True)
   out.append((method,run,str(c),idx,mi))
 return out

def measure(values,valid,mods):
 rows=[]
 for method,run,c,idx,mi in mods:
  sel=valid[idx];n=int(sel.sum());total=len(idx)
  vals=[];nmir=0
  if n:
   counts=np.bincount(mi[sel]);used=counts>0;nmir=int(used.sum())
   for v in values:
    sums=np.bincount(mi[sel],weights=v[idx][sel],minlength=len(counts));vals.append(float((sums[used]/counts[used]).mean()))
  else: vals=[np.nan]*3
  rows.append(dict(method=method,run=run,community=c,discovery_edges=total,common_estimable_edges=n,coverage=n/total if total else np.nan,represented_mirnas=nmir,covid_aligned_rho=vals[0],sepsis_aligned_rho=vals[1],healthy_aligned_rho=vals[2],covid_minus_sepsis=vals[0]-vals[1],covid_minus_healthy=vals[0]-vals[2]))
 return rows

def evaluate(x,y,ii,jj,sign,groups,mods,base_valid=None):
 values=[];valid=[]
 for ix in groups:
  r,v=edge_rho(x[:,ix],y[:,ix],ii,jj);values.append(r*sign);valid.append(v)
 common=np.logical_and.reduce(valid)
 if base_valid is not None:common &=base_valid
 return measure(values,common,mods),values,valid,common

def main():
 root=Path(__file__).resolve().parents[1];archive=root.parent/'phase1'
 require(root.name.lower()=='phase2' and archive.is_dir(),'Place script inside phase2/Scripts')
 out=root/'Results'/'Step14B_Discovery_Disease_Context'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True,exist_ok=False)
 summary={'step':'P2-Step14B','status':'BLOCKED_OR_ERROR','phase1_write_operations_by_script':0,'script_sha256':sha(Path(__file__)),'sources':{k:v[2] for k,v in SOURCES.items()},'versions':{'python':platform.python_version(),'numpy':np.__version__,'pandas':pd.__version__},'errors':[]}
 dump(out/'disease_context_policy.json',POLICY)
 try:
  mem=read_bundle(root,'13A');prior=read_bundle(root,'14A');require(prior['models']['primary']['significant_holm']==0,'Unexpected upstream status')
  keys=['D4_FROZEN_ANALYSIS_COHORT_72.csv','D3B_MRNA_TMM_NORMALIZED_CPM_15083x72.csv.gz','D3B_MIRNA_TMM_NORMALIZED_CPM_428x72.csv.gz','D7C_FROZEN_STABLE_ASSOCIATION_EDGES.csv.gz']
  paths={}
  for k in keys:
   rel,want=FILES[k];p=(archive/rel).resolve();require(p.is_relative_to(archive.resolve()) and sha(p)==want,'Frozen Phase1 input mismatch: '+k);paths[k]=p
  summary['phase1_inputs']={k:FILES[k][1] for k in keys}
  co=pd.read_csv(paths[keys[0]],dtype=str,keep_default_na=False);require(len(co)==72 and all(co[k].is_unique for k in ['subject_id','mRNA_gsm','miRNA_gsm']),'Invalid cohort')
  g=co.disease_state.map(group).to_numpy();require(Counter(g)==Counter({'COVID19':35,'SEPSIS':22,'HEALTHY':15}),'Group counts mismatch')
  st=pd.read_csv(paths[keys[3]],dtype={'mRNA_id':str,'miRNA_id':str},keep_default_na=False);require(len(st)==11531 and not st.duplicated(['mRNA_id','miRNA_id']).any(),'Edge family mismatch')
  a=sorted(set(st.mRNA_id));b=sorted(set(st.miRNA_id));require(len(a)==4467 and len(b)==41,'Unexpected node counts')
  ai={v:i for i,v in enumerate(a)};bi={v:i for i,v in enumerate(b)};ii=st.mRNA_id.map(ai).to_numpy();jj=st.miRNA_id.map(bi).to_numpy()
  x=matrix(paths[keys[1]],co,a,'MRNA',15083);y=matrix(paths[keys[2]],co,b,'MIRNA',428)
  reference=pd.to_numeric(st.partial_spearman_rho).to_numpy();sign=np.sign(reference);require(np.isfinite(reference).all() and (abs(reference)>=.30-1e-12).all(),'Invalid discovery rho')
  full=np.flatnonzero(g!='SEPSIS');ar,av=residual_ranks(x[:,full],(g[full]=='COVID19').astype(int));br,bv=residual_ranks(y[:,full],(g[full]=='COVID19').astype(int));replay=np.einsum('ij,ij->i',ar[ii],br[jj]);err=float(np.max(abs(replay-reference)));require(err<=1e-8 and (av[ii]&bv[jj]).all(),'Discovery effect replay failed')
  mods=module_index(mem,st);require(len(mods)==38,'Expected 38 modules')
  indices=[np.flatnonzero(g==k) for k in GROUPS];rows,values,valid,common=evaluate(x,y,ii,jj,sign,indices,mods)
  pd.DataFrame(rows).to_csv(out/'full_group_module_contrasts.csv',index=False)
  ed=st[['mRNA_id','miRNA_id']].copy();ed['discovery_rho']=reference
  for k,v,ok in zip(GROUPS,values,valid):ed[k.lower()+'_aligned_rho']=np.where(ok,v,np.nan);ed[k.lower()+'_estimable']=ok
  ed['common_estimable']=common;ed.to_csv(out/'full_group_edge_correlations.csv.gz',index=False,compression='gzip')
  draws=[];samples=[]
  for i,seed in enumerate(SEEDS):
   rng=np.random.default_rng(seed); ix=[np.sort(rng.choice(z,15,replace=False)) for z in indices]
   rr,_,_,_=evaluate(x,y,ii,jj,sign,ix,mods,common)
   draws.extend(dict(seed=seed,**r) for r in rr)
   for k,j in zip(GROUPS,ix):samples.extend(dict(seed=seed,group=k,subject_id=co.subject_id.iloc[n]) for n in j)
   if (i+1)%25==0:print(f'Equal-size draws {i+1}/{len(SEEDS)}',flush=True)
  d=pd.DataFrame(draws);d.to_csv(out/'matched_size_module_draws.csv.gz',index=False,compression='gzip');pd.DataFrame(samples).to_csv(out/'matched_size_subjects.csv.gz',index=False,compression='gzip')
  stats=[]
  for (m,r,c),q in d.groupby(['method','run','community']):
   rec={'method':m,'run':r,'community':c,'draws':len(q)}
   for k in ['coverage','covid_minus_sepsis','covid_minus_healthy']:
    v=q[k].dropna();rec.update({k+'_estimable_draws':len(v),k+'_median':v.median(),k+'_p025':v.quantile(.025),k+'_p975':v.quantile(.975)})
   stats.append(rec)
  pd.DataFrame(stats).to_csv(out/'matched_size_module_summary.csv',index=False)
  f=pd.DataFrame(rows);summary.update(status='DISEASE_CONTEXT_COMPLETE_REVIEW_REQUIRED',discovery_replay_max_error=err,group_sizes=dict(Counter(g)),common_estimable_edges=int(common.sum()),module_count=len(rows),draws=len(SEEDS),module_draw_records=len(d),full_group_median_module_coverage=float(f.coverage.median()),full_group_median_covid_minus_sepsis=float(f.covid_minus_sepsis.median()),full_group_median_covid_minus_healthy=float(f.covid_minus_healthy.median()))
 except Exception as e:
  summary['errors'].append(str(e));(out/'error_traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
 dump(out/'step14b_summary.json',summary)
 pd.DataFrame([dict(file=p.name,bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/'output_manifest.csv',index=False)
 bundle=out/'Step14B_review_bundle.zip'
 with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
  for p in sorted(out.iterdir()):
   if p.is_file() and p!=bundle:z.write(p,p.name)
 print('\n=== PHASE II / STEP 14B ===');print('Status:',summary['status']);print('Common estimable edges:',summary.get('common_estimable_edges'),'| Modules:',summary.get('module_count'),'| Draws:',summary.get('draws'))
 print('Median module COVID minus sepsis:',summary.get('full_group_median_covid_minus_sepsis'));print('Median module COVID minus healthy:',summary.get('full_group_median_covid_minus_healthy'))
 if summary['errors']:print('Error:',summary['errors'][0])
 print('Upload:',bundle);print('Exploratory discovery-cohort contrasts; no confirmatory disease-specificity claim or Phase1 writes.')
 return 0 if not summary['errors'] else 1
if __name__=='__main__':raise SystemExit(main())
