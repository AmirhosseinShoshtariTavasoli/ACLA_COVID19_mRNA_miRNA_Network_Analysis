#!/usr/bin/env python3
"""Post-hoc descriptive comparison of external replication by frozen regulatory annotation."""
import hashlib, json, zipfile, io, traceback, platform
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import pandas as pd

D9='GSE243219_NEW_PROJECT/08_NETWORK_CONSTRUCTION/D9_FINAL_MULTILAYER_NETWORK_CONSTRUCTION_20260906_001001/D9_MRNA_MIRNA_ASSOCIATION_EDGES.csv'
D9_HASH='1b79f1b1a945ef8ee0c9b159e7e9504ec99cd33004153734aae0fc9a0d11f5fa'
SOURCES={
 '12A':('Step12A_External_Association_Replication','20261214T202656_903057Z','30b97792e18cfdc28b5f56cc7e44428abd64e9746968b6b353530b31e6b84944'),
 '14B':('Step14B_Discovery_Disease_Context','20261215T060027_330421Z','11d9e2ab72b7b3320c86bf9ad66e49c3507fbdc5ccd7aa2a0114d6cacd4328ce')}
MODELS={'primary':8968,'depth_sensitivity':8965,'icu_sensitivity':8968,'unadjusted_sensitivity':8968}
KEY=['mRNA_id','miRNA_id']
METRICS=['aligned_rho','same_direction','replicated_bh','replicated_by','replicated_bh_effect_ge_030']
POLICY={
 'timing':'Exploratory analysis specified after Step14B and after overall external replication results were known.',
 'annotation':'Frozen D9 regulatory_eligible flag: TarBase experimental evidence or TargetScan and miRDB consensus; association-only includes edges without sufficient annotation, not established non-targets.',
 'primary':'All estimable Step12A primary edges. Compare signed-direction aligned external rho and BH/BY replication descriptively by annotation status. No new edge tests.',
 'standardization':'Exact strata of miRNA identity, discovery sign and fixed absolute discovery rho bins [0,.4,.5,.6,.7,.8,1.000001). Keep only strata with both annotation classes. Within each miRNA average stratum differences weighted by min(group counts); then average equally across represented miRNAs. Also report edge-overlap-weighted estimate and covered edge counts.',
 'sensitivity':'Repeat standardization adding discovery subsample same-sign selection frequency bins [0,.5,.8,1.000001), and for all three existing sensitivity models. No tuning after results.',
 'limitations':['Annotation not randomized; database and identifier coverage biases, shared genes/miRNAs/patients, residual confounding and discovery selection remain.','No independent-edge tests, confidence intervals or causal interpretation. External association transport does not validate regulatory direction.','No new association fits; Phase1 read-only.']}

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def require(v,msg):
 if not v: raise ValueError(msg)
def read(z,n): return pd.read_csv(io.BytesIO(z.read(n)),compression='gzip' if n.endswith('.gz') else None,dtype={k:str for k in KEY},keep_default_na=False)
def verify_bundle(root,k):
 stage,run,dig=SOURCES[k];p=root/'Results'/stage/run/f'Step{k}_review_bundle.zip'
 require(sha(p)==dig,'Upstream hash mismatch '+k)
 with zipfile.ZipFile(p) as z:
  require(z.testzip() is None,'ZIP CRC error '+k)
 return p

def annotations(d,base):
 require({'mRNA_SYMBOL','miRNA_ID','association_score','regulatory_eligible'}<=set(d.columns),'D9 schema mismatch')
 a=d[['mRNA_SYMBOL','miRNA_ID','association_score','regulatory_eligible']].rename(columns={'mRNA_SYMBOL':'mRNA_id','miRNA_ID':'miRNA_id','association_score':'d9_rho'}).copy()
 b=a.regulatory_eligible.astype(str).str.strip().str.lower().map({'true':1,'yes':1,'1':1,'1.0':1,'y':1,'t':1,'false':0,'no':0,'0':0,'0.0':0,'n':0,'f':0})
 require(b.notna().all(),'Unknown regulatory flag');a['regulatory']=b.astype(int);a=a.drop(columns='regulatory_eligible')
 require(len(a)==11531 and not a.duplicated(KEY).any() and a.regulatory.sum()==1978,'D9 count/flag QC failed')
 require(len(base)==11531 and not base.duplicated(KEY).any(),'Step14B edge QC failed')
 j=a.merge(base[KEY+['discovery_rho']],on=KEY,how='outer',validate='one_to_one',indicator=True)
 require((j._merge=='both').all(),'D9 vs frozen edge identity mismatch')
 require(np.allclose(j.d9_rho,j.discovery_rho,rtol=0,atol=1e-10),'D9 effect mismatch')
 return a

def prepare(a,d,expected):
 require(len(d)==expected and not d.duplicated(KEY).any(),'Replication count or identity mismatch')
 require(pd.to_numeric(d.estimable).eq(1).all(),'Unexpected nonestimable records')
 j=d.merge(a,on=KEY,how='left',validate='one_to_one',indicator=True)
 require((j._merge=='both').all(),'Missing regulatory annotation')
 require(np.allclose(j.full_rho,j.d9_rho,rtol=0,atol=1e-10),'Discovery rho mismatch')
 j['aligned_rho']=np.sign(j.full_rho)*j.external_rho
 require(np.isfinite(j[METRICS+['full_rho','same_sign_selected_frequency']].to_numpy(float)).all(),'Nonfinite values')
 for m in METRICS[1:]: require(j[m].isin([0,1]).all(),'Invalid binary metric '+m)
 require((j.full_rho.abs()<=1+1e-10).all() and (j.external_rho.abs()<=1+1e-10).all(),'Invalid correlation')
 require(((j.same_sign_selected_frequency>=0)&(j.same_sign_selected_frequency<=1)).all(),'Invalid frequency')
 j['sign']=np.where(j.full_rho>0,'positive','negative')
 j['rho_bin']=pd.cut(j.full_rho.abs(),[0,.4,.5,.6,.7,.8,1.000001],right=False,labels=False)
 j['freq_bin']=pd.cut(j.same_sign_selected_frequency,[0,.5,.8,1.000001],right=False,labels=False)
 require(j[['rho_bin','freq_bin']].notna().all().all(),'Stratum bin missing')
 return j.drop(columns='_merge')

def standardized(j,model,with_freq):
 cols=['miRNA_id','sign','rho_bin']+(['freq_bin'] if with_freq else [])
 rows=[]; label='rho_and_frequency' if with_freq else 'rho_only'
 for keys,g in j.groupby(cols,sort=True):
  x=g[g.regulatory==1];y=g[g.regulatory==0]
  if x.empty or y.empty: continue
  row=dict(zip(cols,keys));row.update(model=model,stratification=label,n_reg=len(x),n_assoc=len(y),overlap_weight=min(len(x),len(y)))
  for m in METRICS: row['delta_'+m]=float(x[m].mean()-y[m].mean())
  rows.append(row)
 s=pd.DataFrame(rows);require(not s.empty,'No overlapping strata')
 mir=[]
 for k,g in s.groupby('miRNA_id'):
  row=dict(model=model,stratification=label,miRNA_id=k,n_strata=len(g),n_reg=int(g.n_reg.sum()),n_assoc=int(g.n_assoc.sum()),overlap_weight=int(g.overlap_weight.sum()))
  for m in METRICS:row['delta_'+m]=float(np.average(g['delta_'+m],weights=g.overlap_weight))
  mir.append(row)
 t=pd.DataFrame(mir)
 summary=dict(model=model,stratification=label,overlap_strata=len(s),represented_mirnas=len(t),eligible_mirnas=int(j.miRNA_id.nunique()),covered_reg=int(s.n_reg.sum()),covered_assoc=int(s.n_assoc.sum()),total_reg=int(j.regulatory.sum()),total_assoc=int((1-j.regulatory).sum()))
 for m in METRICS:
  summary['macro_delta_'+m]=float(t['delta_'+m].mean())
  summary['overlap_weighted_delta_'+m]=float(np.average(s['delta_'+m],weights=s.overlap_weight))
 return s,t,summary

def analyze(a,z,out):
 raw=[];strata=[];mir=[];summ=[];edge_tables=[]
 for model,n in MODELS.items():
  j=prepare(a,read(z,model+'_edge_results.csv'),n)
  for reg,g in j.groupby('regulatory'):
   row=dict(model=model,regulatory=int(reg),discovery_edges=int((a.regulatory==reg).sum()),eligible_edges=len(g),represented_mirnas=int(g.miRNA_id.nunique()),mean_abs_discovery_rho=float(g.full_rho.abs().mean()))
   for m in METRICS: row['mean_'+m]=float(g[m].mean())
   raw.append(row)
  for b in [False,True]:
   s,t,u=standardized(j,model,b);strata.append(s);mir.append(t);summ.append(u)
  edge_tables.append(j[KEY+['regulatory','full_rho','external_rho','aligned_rho','same_sign_selected_frequency']+METRICS[1:]].assign(model=model))
 pd.DataFrame(raw).to_csv(out/'annotation_raw_comparison.csv',index=False)
 pd.concat(strata,ignore_index=True).to_csv(out/'common_support_strata.csv',index=False)
 pd.concat(mir,ignore_index=True).to_csv(out/'standardized_mirna_differences.csv',index=False)
 pd.DataFrame(summ).to_csv(out/'standardized_comparison.csv',index=False)
 pd.concat(edge_tables,ignore_index=True).to_csv(out/'annotation_edge_results.csv.gz',index=False,compression='gzip')
 return raw,summ

def main():
 root=Path(__file__).resolve().parents[1];archive=root.parent/'phase1'
 require(root.name.lower()=='phase2' and archive.is_dir(),'Place script in phase2/Scripts')
 out=root/'Results'/'Step15A_Regulatory_Evidence_Replication'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True,exist_ok=False)
 summary=dict(step='P2-Step15A',status='BLOCKED_OR_ERROR',sources={k:v[2] for k,v in SOURCES.items()},script_sha256=sha(Path(__file__)),phase1_input_sha256=D9_HASH,phase1_write_operations_by_script=0,versions={'python':platform.python_version(),'numpy':np.__version__,'pandas':pd.__version__},errors=[])
 try:
  (out/'regulatory_comparison_policy.json').write_text(json.dumps(POLICY,indent=2),encoding='utf-8')
  p12=verify_bundle(root,'12A');p14=verify_bundle(root,'14B');p=archive/D9
  require(sha(p)==D9_HASH,'Frozen D9 hash mismatch')
  with zipfile.ZipFile(p14) as z:base=read(z,'full_group_edge_correlations.csv.gz')
  a=annotations(pd.read_csv(p,dtype=str,keep_default_na=False).assign(association_score=lambda x:pd.to_numeric(x.association_score)),base)
  with zipfile.ZipFile(p12) as z:raw,summ=analyze(a,z,out)
  summary.update(status='REGULATORY_COMPARISON_COMPLETE_REVIEW_REQUIRED',raw=raw,standardized=summ)
 except Exception as e:
  summary['errors'].append(str(e));(out/'error_traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
 (out/'step15a_summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False),encoding='utf-8')
 pd.DataFrame([dict(file=p.name,bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/'output_manifest.csv',index=False)
 bundle=out/'Step15A_review_bundle.zip'
 with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
  for p in sorted(out.iterdir()):
   if p.is_file() and p!=bundle:z.write(p,p.name)
 print('\n=== PHASE II / STEP 15A ===');print('Status:',summary['status'])
 for r in summary.get('raw',[]):
  if r['model']=='primary':print('Primary',r)
 for r in summary.get('standardized',[]):
  if r['model']=='primary':print(r['stratification'],'macro delta rho:',r['macro_delta_aligned_rho'],'macro delta BH:',r['macro_delta_replicated_bh'],'miRNAs:',r['represented_mirnas'],'covered edges:',r['covered_reg']+r['covered_assoc'])
 for e in summary['errors']:print('Error:',e)
 print('Upload:',bundle);print('Exploratory descriptive comparison; no new association fits or Phase1 writes.')
if __name__=='__main__':main()
