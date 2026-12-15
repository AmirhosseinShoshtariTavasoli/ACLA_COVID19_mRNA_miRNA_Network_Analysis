"""Phase II Step 15B: descriptive integration of existing evidence; no new tests."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, zipfile, io, traceback
import numpy as np
import pandas as pd

SOURCES={
 '15A':('Step15A_Regulatory_Evidence_Replication','20261215T060433_964483Z','571e538ff387f7554326739cde826ccb58bac49dc6105438e0e9f90c0ea2b456'),
 '13A':('Step13A_Frozen_Community_Replication','20261214T203428_688583Z','adc0278927a68c35673b0e490ebcee47fa3d9f4e2d61b3314d128bd2af47a69a'),
 '13B':('Step13B_Module_Replication_Null','20261214T203751_035307Z','d8de03ce76c88b8b71c39e796d8ef29fd8f67e1ff456a47f68fd22913be6a2f4'),
 '09A':('Step09A_Paired_Patient_Resampling','20261214T193633_180561Z','72e293607b2e3d855215bf357e4e1a97d3860f2a084fe2a62abe978c0c40109e'),
}
KEY=['mRNA_id','miRNA_id']; MODELS={'primary':8968,'depth_sensitivity':8965,'icu_sensitivity':8968,'unadjusted_sensitivity':8968}
POLICY={
 'timing':'Exploratory evidence integration specified after Steps 09A, 12A, 13B and 15A; not a new independent test.',
 'background':'All 8968 eligible primary discovery edges. Three edges absent from depth sensitivity cannot meet all-four replication.',
 'robust_bh':'BH FDR <=0.05 in discovery direction in all four existing external models.',
 'conservative_core':'Robust BH plus primary BY FDR <=0.05; no claim of joint FDR control for this selected subset.',
 'discovery_stable':'Same-sign edge selection frequency >=0.80 in the 50 fixed-universe discovery subsamples.',
 'effect_flag':'Primary absolute external rho >=0.30; report as separate flag.',
 'regulatory':'Frozen annotation is separate evidence, not a requirement for replication or proof of causation.',
 'module_sets':'All 38 fixed definitions, only internal eligible edges. Gene sets are deduplicated mRNA endpoints. Background is the eligible mRNA endpoints in the respective scope. Module null-test flags are descriptive and not used for selection.',
 'limitations':['Selection uses existing outcomes; not a new validation.','Sensitivity models reuse subjects and are not independent.','Gene sets inherit degree and miRNA composition biases; enrichment requires appropriate background and cautious interpretation.','No severity or disease-specificity claim; no Phase1 access.']}

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def need(x,msg):
 if not x: raise ValueError(msg)
def read(z,n):
 return pd.read_csv(io.BytesIO(z.read(n)),compression='gzip' if n.endswith('.gz') else None,dtype={k:str for k in KEY},keep_default_na=False)
def verify(p,k):
 need(sha(p)==SOURCES[k][2],f'Upstream hash mismatch {k}')
 with zipfile.ZipFile(p) as z: need(z.testzip() is None,f'ZIP CRC error {k}')

def analyze(paths,out):
 for k,p in paths.items():verify(p,k)
 with zipfile.ZipFile(paths['15A']) as z:d=read(z,'annotation_edge_results.csv.gz')
 with zipfile.ZipFile(paths['09A']) as z:stab=read(z,'stable_edge_resampling.csv')
 with zipfile.ZipFile(paths['13A']) as z:mem=read(z,'frozen_membership.csv'); mods=read(z,'module_replication.csv')
 with zipfile.ZipFile(paths['13B']) as z:null=read(z,'module_null_tests.csv')
 need(len(stab)==11531 and not stab.duplicated(KEY).any(),'Discovery stability keys')
 need(len(d)==35869 and not d.duplicated(['model']+KEY).any(),'Edge/model keys')
 need(d.groupby('model').size().to_dict()==MODELS,'Unexpected model counts')
 for c in ['regulatory','same_direction','replicated_bh','replicated_by','replicated_bh_effect_ge_030']:
  need(d[c].isin([0,1]).all(),'Invalid binary flag '+c)
 need(np.isfinite(d[['full_rho','external_rho','aligned_rho','same_sign_selected_frequency']].to_numpy(float)).all(),'Nonfinite effects')
 need(np.allclose(d.aligned_rho,np.sign(d.full_rho)*d.external_rho,rtol=0,atol=1e-12),'Aligned effect mismatch')
 need(((d.same_sign_selected_frequency>=0)&(d.same_sign_selected_frequency<=1)).all(),'Invalid frequency')
 need((d.replicated_bh<=d.same_direction).all() and (d.replicated_by<=d.same_direction).all(),'Replication direction mismatch')
 ref=d[d.model=='primary'].drop(columns='model').copy()
 st=stab[KEY+['full_rho','same_sign_selected_frequency']].rename(columns={'full_rho':'ref_full_rho','same_sign_selected_frequency':'ref_freq'})
 for m in MODELS:
  g=d[d.model==m];j=g.merge(st,on=KEY,how='left',validate='one_to_one')
  need(np.allclose(j.full_rho,j.ref_full_rho,rtol=0,atol=1e-12) and np.allclose(j.same_sign_selected_frequency,j.ref_freq,rtol=0,atol=1e-12),'Stability mismatch '+m)
  if m=='primary':continue
  q=g[KEY+['regulatory','replicated_bh','replicated_by','external_rho']].rename(columns={c:m+'_'+c for c in ['regulatory','replicated_bh','replicated_by','external_rho']})
  ref=ref.merge(q,on=KEY,how='left',validate='one_to_one')
  reg=ref[m+'_regulatory'];need((reg.isna()|reg.eq(ref.regulatory)).all(),'Annotation mismatch '+m)
  ref['eligible_'+m]=reg.notna().astype(int);ref=ref.drop(columns=m+'_regulatory')
  for c in ['replicated_bh','replicated_by']:ref[m+'_'+c]=ref[m+'_'+c].fillna(0).astype(int)
 ref['robust_bh']=ref[['replicated_bh']+[m+'_replicated_bh' for m in MODELS if m!='primary']].eq(1).all(axis=1).astype(int)
 ref['conservative_core']=(ref.robust_bh.eq(1)&ref.replicated_by.eq(1)).astype(int)
 ref['discovery_stable']=ref.same_sign_selected_frequency.ge(.8).astype(int)
 ref['effect_ge_030']=ref.external_rho.abs().ge(.3).astype(int)
 ref['core_and_stable']=(ref.conservative_core.eq(1)&ref.discovery_stable.eq(1)).astype(int)
 ref['core_and_effect']=(ref.conservative_core.eq(1)&ref.effect_ge_030.eq(1)).astype(int)
 ref['core_regulatory']=(ref.conservative_core.eq(1)&ref.regulatory.eq(1)).astype(int)
 need(int(ref.robust_bh.sum())==2702,'All-four BH mismatch')
 flags=['replicated_bh','replicated_by','robust_bh','conservative_core','discovery_stable','core_and_stable','core_and_effect','core_regulatory']
 def metrics(g):
  x={'eligible_edges':len(g),'eligible_mrnas':g.mRNA_id.nunique(),'eligible_mirnas':g.miRNA_id.nunique(),'regulatory_edges':int(g.regulatory.sum())}
  for f in flags:
   t=g[g[f].eq(1)];x[f+'_edges']=len(t);x[f+'_mrnas']=t.mRNA_id.nunique();x[f+'_mirnas']=t.miRNA_id.nunique()
  return x
 overall=[dict(scope='all',**metrics(ref))]+[dict(scope=('regulatory' if k else 'association_only'),**metrics(g)) for k,g in ref.groupby('regulatory')]
 mir=[dict(miRNA_id=k,**metrics(g)) for k,g in ref.groupby('miRNA_id')]
 need(len(mem)==4*4508 and not mem.duplicated(['method','node']).any(),'Membership alignment')
 need(len(mods[mods.model=='primary'])==38 and len(null)==76,'Module counts')
 need(not null.duplicated(['method','run','community','scheme']).any(),'Null duplicate')
 # Read actual frozen membership, retain all modules including zero eligible edges.
 scopes=[];sets=[]
 def gene_sets(g,method,run,community):
  for label,f in [('eligible_background',None),('robust_bh','robust_bh'),('conservative_core','conservative_core'),('core_and_stable','core_and_stable'),('core_regulatory','core_regulatory')]:
   t=g if f is None else g[g[f].eq(1)]
   for gene in sorted(t.mRNA_id.unique()):sets.append(dict(method=method,run=run,community=community,gene_set=label,mRNA_id=gene))
 gene_sets(ref,'all_network','all','all')
 for (method,run),m in mem.groupby(['method','run']):
  a=m[m.modality=='mRNA'].set_index('node').community;b=m[m.modality=='miRNA'].set_index('node').community
  g=ref.assign(mrna_community=ref.mRNA_id.map(a),mirna_community=ref.miRNA_id.map(b))
  need(g[['mrna_community','mirna_community']].notna().all().all(),'Missing community')
  for c in sorted(m.community.unique()):
   t=g[g.mrna_community.eq(c)&g.mirna_community.eq(c)]
   row=mods[(mods.method==method)&(mods.run==run)&(mods.community==c)&(mods.model=='primary')]
   need(len(row)==1 and len(t)==int(row.iloc[0].eligible_edges),'Module edge count mismatch')
   q=null[(null.method==method)&(null.run==run)&(null.community==c)]
   need(len(q)==2,'Missing null tests')
   pass_both=q.positive_signal_holm.astype(str).str.lower().isin(['true','1']).all()
   scopes.append(dict(method=method,run=run,community=c,positive_module_both_nulls=bool(pass_both),**metrics(t)))
   gene_sets(t,method,run,c)
 need(len(scopes)==38,'Missing modules')
 ref.to_csv(out/'edge_evidence_core.csv.gz',index=False,compression='gzip')
 pd.DataFrame(overall).to_csv(out/'evidence_summary.csv',index=False)
 pd.DataFrame(mir).to_csv(out/'mirna_evidence_summary.csv',index=False)
 pd.DataFrame(scopes).to_csv(out/'module_evidence_summary.csv',index=False)
 pd.DataFrame(sets).to_csv(out/'enrichment_gene_sets.csv.gz',index=False,compression='gzip')
 return dict(overall=overall,modules=len(scopes),gene_set_records=len(sets),mirnas=len(mir),both_null_modules=sum(x['positive_module_both_nulls'] for x in scopes))

def main():
 root=Path(__file__).resolve().parents[1];need(root.name.lower()=='phase2','Place in phase2/Scripts')
 out=root/'Results'/'Step15B_Replicated_Evidence_Core'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True,exist_ok=False)
 summary=dict(step='P2-Step15B',status='BLOCKED_OR_ERROR',sources={k:v[2] for k,v in SOURCES.items()},script_sha256=sha(Path(__file__)),errors=[])
 (out/'evidence_core_policy.json').write_text(json.dumps(POLICY,indent=2),encoding='utf-8')
 try:
  paths={k:root/'Results'/v[0]/v[1]/f'Step{k}_review_bundle.zip' for k,v in SOURCES.items()}
  summary.update(analyze(paths,out));summary['status']='EVIDENCE_CORE_COMPLETE_REVIEW_REQUIRED'
 except Exception as e:
  summary['errors'].append(str(e));(out/'error_traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
 (out/'step15b_summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False),encoding='utf-8')
 pd.DataFrame([dict(file=p.name,bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/'output_manifest.csv',index=False)
 bundle=out/'Step15B_review_bundle.zip'
 with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
  for p in sorted(out.iterdir()):
   if p.is_file() and p!=bundle:z.write(p,p.name)
 print('\n=== PHASE II / STEP 15B ===');print('Status:',summary['status'])
 for r in summary.get('overall',[]):print(r['scope'],{k:v for k,v in r.items() if k.endswith('_edges')})
 print('Modules:',summary.get('modules'),'| Gene set records:',summary.get('gene_set_records'))
 for e in summary['errors']:print('Error:',e)
 print('Upload:',bundle);print('Descriptive integration only; no new tests or Phase1 access.')
if __name__=='__main__':main()
