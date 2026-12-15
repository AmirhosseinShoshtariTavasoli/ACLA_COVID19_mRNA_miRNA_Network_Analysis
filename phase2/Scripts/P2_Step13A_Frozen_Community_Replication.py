#!/usr/bin/env python3
"""Descriptive external replication of frozen discovery modules; no refitting or Phase1 access."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, zipfile, io, traceback, platform
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
SOURCES={
 '07A':('Step07A_Real_Network_Benchmark','20261214T175929_000386Z','1b9361db51cb036d570402259c722fa4514bbda74c6d622d6279c83c3ccd3271'),
 '07B':('Step07B_Leiden_Bipartite_Benchmark','20261214T185925_239035Z','d8c7dcb1f891a82f8e63cf057ece7f52e03aa679b04286c8d7e40e979f77b5b1'),
 '11D':('Step11D_External_Filtering_Normalization','20261214T202209_893948Z','7b6c3f0e455681174a86ed1439efe4f9337cc1b5982958a31307a623ab83e77f'),
 '12A':('Step12A_External_Association_Replication','20261214T202656_903057Z','30b97792e18cfdc28b5f56cc7e44428abd64e9746968b6b353530b31e6b84944'),
 '12B':('Step12B_Global_Replication_Null','20261214T203011_988212Z','fe84de6cc9dd4958cce29d89d8063ff7b44855ee4602413bdd02f2e1bf73b2de')}
KEY=['mRNA_id','miRNA_id']; MODELS=['primary','depth_sensitivity','icu_sensitivity','unadjusted_sensitivity']
METHODS={'historical_acla':'07A','python_louvain':'07A','leiden_modularity':'07B','barber_refinement':'07B'}
POLICY={'timing':'Specified after Step12A/B; descriptive external validation, not prospective confirmation.',
 'partitions':'Historical seed42 A-CLA; for each other method select discovery-only medoid maximizing mean pairwise ARI over all 50 seeds (ties within 1e-12 use lowest seed). No external outcomes used in selection.',
 'metrics':'Within-community edge replication using original discovery signs and Step12A family-wide BH/BY q-values. Denominators: all discovery edges for eligibility, eligible estimable edges for replication. Report within and between separately, plus miRNA-balanced mean aligned rho. No new edge-level or module-level tests.',
 'limitations':['Different methods have different module counts and membership; module numbers are not aligned across methods.','Coverage and dependence differ across modules; no independent-edge p-values or rankings implying superiority.','This tests transport of associations in fixed modules, not independent community reconstruction or disease specificity.','External results already observed; any later selected module needs independent confirmation.']}
def require(ok,msg):
 if not ok: raise ValueError(msg)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def dump(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')
def csvz(z,n):return pd.read_csv(io.BytesIO(z.read(n)),dtype={k:str for k in KEY},keep_default_na=False)
def source(root,k):
 stage,run,digest=SOURCES[k];p=root/'Results'/stage/run/f'Step{k}_review_bundle.zip'
 require(sha(p)==digest,'Bundle hash mismatch: '+k)
 z=zipfile.ZipFile(p);require(z.testzip() is None,'ZIP CRC failure: '+k);return z
def medoid(z,method):
 d=csvz(z,'pairwise_stability.csv');d=d[d.method==method].copy()
 names=[f'{method}_{i}' for i in range(50)]; valid=set(names)
 require(len(d)==1225 and set(d.run_a)|set(d.run_b)==valid,'Invalid medoid pair set')
 pairs=[tuple(sorted((a,b))) for a,b in zip(d.run_a,d.run_b)]
 require(len(set(pairs))==1225 and all(a!=b for a,b in pairs),'Duplicate pair')
 vals=pd.to_numeric(d.ARI);require(np.isfinite(vals).all() and vals.between(-1,1).all(),'Invalid ARI')
 scores={n:float(vals[(d.run_a==n)|(d.run_b==n)].mean()) for n in names}
 require(all(int(((d.run_a==n)|(d.run_b==n)).sum())==49 for n in names),'Missing medoid pairs')
 best=max(scores.values()); chosen=next(n for n in names if best-scores[n]<=1e-12)
 return chosen,scores

def summarize(g,model):
 elig='sensitivity_eligible' if model=='depth_sensitivity' else 'primary_eligible'
 n=len(g); e=g[g[elig]==1]; t=e[e.estimable==1]; nt=len(t)
 def frac(a,b):return float(a/b) if b else None
 return dict(discovery_edges=n,eligible_edges=len(e),estimable_edges=nt,eligible_fraction=frac(len(e),n),estimable_fraction=frac(nt,n),
  distinct_tested_mrna=int(t.mRNA_id.nunique()),distinct_tested_mirna=int(t.miRNA_id.nunique()),
  same_direction=int(t.same_direction.sum()),same_direction_fraction=frac(t.same_direction.sum(),nt),
  replicated_bh=int(t.replicated_bh.sum()),replicated_bh_fraction=frac(t.replicated_bh.sum(),nt),replicated_by=int(t.replicated_by.sum()),replicated_by_fraction=frac(t.replicated_by.sum(),nt),
  replicated_bh_effect_ge_030=int(t.replicated_bh_effect_ge_030.sum()),
  replicated_all_four=int(t.all_four_bh.sum()),replicated_all_four_fraction=frac(t.all_four_bh.sum(),nt),
  mean_aligned_rho=float(t.aligned.mean()) if nt else None,median_aligned_rho=float(t.aligned.median()) if nt else None,
  macro_mean_aligned_rho=float(t.groupby('miRNA_id').aligned.mean().mean()) if nt else None)
def analyze(zs,out):
 old=json.loads(zs['07A'].read('aligned_partitions.json'));new=json.loads(zs['07B'].read('aligned_partitions.json'))
 nodes=old['nodes'];require(nodes==new['nodes'] and len(nodes)==len(set(nodes))==4508,'Node universe mismatch')
 base=csvz(zs['11D'],'stable_edge_eligibility.csv'); require(len(base)==11531 and not base.duplicated(KEY).any(),'Discovery edge mismatch')
 genes=set(base.mRNA_id);mirs=set(base.miRNA_id);require(len(genes)==4467 and len(mirs)==41 and genes.isdisjoint(mirs) and genes|mirs==set(nodes),'Modality universe mismatch')
 data={}; flags=[]
 for model in MODELS:
  t=csvz(zs['12A'],model+'_edge_results.csv'); el='sensitivity_eligible' if model=='depth_sensitivity' else 'primary_eligible'
  expect=base.loc[base[el].astype(int)==1,KEY];require(not t.duplicated(KEY).any() and set(map(tuple,t[KEY].to_numpy()))==set(map(tuple,expect.to_numpy())),'Edge family mismatch '+model)
  for c in ['estimable','same_direction','replicated_bh','replicated_by','replicated_bh_effect_ge_030']:
   t[c]=pd.to_numeric(t[c]);require(t[c].isin([0,1]).all(),'Flag mismatch '+c)
  require((t.estimable==1).all(),'Unexpected unestimable edge')
  t['aligned']=np.sign(pd.to_numeric(t.full_rho))*pd.to_numeric(t.external_rho);require(np.isfinite(t.aligned).all() and (abs(t.aligned)<=1+1e-12).all() and ((t.aligned>0)==t.same_direction.astype(bool)).all(),'Correlation mismatch')
  flags.append(t.set_index(KEY).replicated_bh.rename(model));data[model]=t[KEY+['estimable','same_direction','replicated_bh','replicated_by','replicated_bh_effect_ge_030','aligned']]
 f=pd.concat(flags,axis=1).fillna(0); allfour=f.eq(1).all(axis=1).astype(int).rename('all_four_bh').reset_index()
 base=base.merge(allfour,on=KEY,how='left',validate='one_to_one');base['all_four_bh']=base.all_four_bh.fillna(0).astype(int)
 for c in ['primary_eligible','sensitivity_eligible']:base[c]=base[c].astype(int)
 require(int(base.all_four_bh.sum())==2702,'All-model replication total mismatch')
 selections=[];scores=[];membership=[];rows=[];pooled=[];pairs=[];mirrows=[]
 for method,src in METHODS.items():
  if method=='historical_acla':name='historical_acla_42'; sc=None
  else:
   name,sc=medoid(zs[src],method);scores.extend(dict(method=method,run=k,mean_pairwise_ARI=v) for k,v in sc.items())
  labs=(old if src=='07A' else new)['partitions'][name];require(len(labs)==len(nodes),'Partition length mismatch');part=dict(zip(nodes,labs))
  selections.append(dict(method=method,run=name,communities=len(set(labs)),mean_pairwise_ARI=None if sc is None else sc[name]))
  membership.extend(dict(method=method,run=name,node=n,modality='mRNA' if n in genes else 'miRNA',community=part[n]) for n in nodes)
  b=base.copy();b['mrna_community']=b.mRNA_id.map(part);b['mirna_community']=b.miRNA_id.map(part);b['within']=b.mrna_community==b.mirna_community
  for model,t in data.items():
   g=b.merge(t,on=KEY,how='left',validate='one_to_one');g['estimable']=g.estimable.fillna(0).astype(int)
   w=g[g.within]
   for c in sorted(set(labs)):
    q=w[w.mrna_community==c]; rec=summarize(q,model)
    rows.append(dict(method=method,run=name,model=model,community=c,mrna_nodes=sum(part[n]==c for n in genes),mirna_nodes=sum(part[n]==c for n in mirs),**rec))
   for typ,sub in [('within',w),('between',g[~g.within]),('all',g)]:pooled.append(dict(method=method,run=name,model=model,edge_class=typ,**summarize(sub,model)))
   if model=='primary':
    for (a,c),sub in g.groupby(['mrna_community','mirna_community']):pairs.append(dict(method=method,run=name,mrna_community=a,mirna_community=c,**summarize(sub,model)))
    for (c,m),sub in w.groupby(['mrna_community','miRNA_id']):mirrows.append(dict(method=method,run=name,community=c,miRNA_id=m,**summarize(sub,model)))
   r=[r for r in rows if r['method']==method and r['model']==model];p=[r for r in pooled if r['method']==method and r['model']==model]
   for k in ['discovery_edges','eligible_edges','estimable_edges','replicated_bh','replicated_by']:
    require(sum(x[k] for x in r)==p[0][k] and p[0][k]+p[1][k]==p[2][k],'Module count reconciliation '+k)
 for fname,records in [('partition_selection.csv',selections),('medoid_scores.csv',scores),('frozen_membership.csv',membership),('module_replication.csv',rows),('within_between_replication.csv',pooled),('primary_module_pair_replication.csv',pairs),('primary_module_mirna_replication.csv',mirrows)]:pd.DataFrame(records).to_csv(out/fname,index=False)
 primary=[r for r in pooled if r['model']=='primary' and r['edge_class']=='within'];return selections,primary,len(rows)
def main():
 require(ROOT.name.lower()=='phase2','Place script in phase2/Scripts')
 out=ROOT/'Results'/'Step13A_Frozen_Community_Replication'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True,exist_ok=False)
 s=dict(step='P2-Step13A',status='BLOCKED_OR_ERROR',sources={k:v[2] for k,v in SOURCES.items()},script_sha256=sha(Path(__file__)),versions={'python':platform.python_version(),'numpy':np.__version__,'pandas':pd.__version__},phase1_access=False,errors=[])
 dump(out/'community_replication_policy.json',POLICY)
 try:
  from contextlib import ExitStack
  with ExitStack() as stack:
   zs={k:stack.enter_context(source(ROOT,k)) for k in SOURCES};selections,primary,n=analyze(zs,out)
  s.update(status='COMMUNITY_REPLICATION_COMPLETE_REVIEW_REQUIRED',selected_partitions=selections,primary_within=primary,module_model_records=n)
 except Exception as exc:
  s['errors'].append(str(exc));(out/'error_traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
 dump(out/'step13a_summary.json',s)
 pd.DataFrame([dict(file=p.name,bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/'output_manifest.csv',index=False)
 bundle=out/'Step13A_review_bundle.zip'
 with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
  for p in sorted(out.iterdir()):
   if p.is_file() and p!=bundle:z.write(p,p.name)
 print('\n=== PHASE II / STEP 13A ===');print('Status:',s['status']);print('Module-model records:',s.get('module_model_records'))
 for r in s.get('primary_within',[]):print(r['method'],r['run'],{k:r[k] for k in ['discovery_edges','eligible_edges','replicated_bh','replicated_by','same_direction_fraction','macro_mean_aligned_rho']})
 if s['errors']:print('Error:',s['errors'][0])
 print('Upload:',bundle);print('Descriptive fixed-module transport only; no Phase1 access.')
 return 0 if not s['errors'] else 1
if __name__=='__main__':raise SystemExit(main())
