"""Covid-03 / Phase II Step 17A: read-only audit of historical drug candidates.
No pharmacological conclusions, new association fits, or Phase1 writes.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, io, json, zipfile, traceback
import xml.etree.ElementTree as ET
import pandas as pd

SOURCES={
 '11D':('Step11D_External_Filtering_Normalization','20261214T202209_893948Z','Step11D_review_bundle.zip','7b6c3f0e455681174a86ed1439efe4f9337cc1b5982958a31307a623ab83e77f'),
 '15B':('Step15B_Replicated_Evidence_Core','20261215T061332_032317Z','Step15B_review_bundle.zip','e67fdb71906d699da03ead5bb7ff8b93f7989ceaf7492c04805991aedc09ed62'),
 '16A':('Step16A_Replicated_Core_Enrichment','20261215T061922_660673Z','Step16A_review_bundle.zip','6983e808122546a7ddf88cb50a045514d520d3648965a9e3c0cf03bfc947f907')}
DOC_REL='GSE243219_NEW_PROJECT/article/03_finalize/whole-article/Bioinformati-Advances-journal01/GSE243219_Supplementary_Tables_S1-S8.docx'
DOC_SHA='c239157f9f04880a521703ebbfedc72d5db5fad7397ae540e4af26721b24ade0'
KEY=['mRNA_id','miRNA_id']
FLAGS=['replicated_bh','replicated_by','robust_bh','conservative_core','core_and_stable','core_regulatory']
POLICY={'scope':'Audit 20 historical focused genes, 30 initial candidate pairs, 6 final VDGEI candidates; preserve historical scores unchanged.',
 'timing':'Exploratory integration after external replication; not a new independent validation.',
 'gene_evidence':'Count incident frozen discovery edges passing the previously defined external replication subsets. Missing/ineligible is not a negative association test.',
 'limitations':['An incident replicated edge is not proof of drug action, target reversal, causal regulation, disease specificity or clinical benefit.', 'Gene coverage is affected by expression and network degree. No ranking by raw edge counts; no new candidate selection.', 'Historical evidence scores are transcribed, not independently revalidated. Drug perturbation and rubric sensitivity require separate steps.']}

def need(ok,msg):
 if not ok: raise ValueError(msg)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def readcsv(z,n):
 return pd.read_csv(io.BytesIO(z.read(n)),compression='gzip' if n.endswith('.gz') else None,keep_default_na=False)
def verify(p,digest):
 need(sha(p)==digest,'Hash mismatch: '+str(p))
 with zipfile.ZipFile(p) as z:
  need(z.testzip() is None,'Corrupt ZIP: '+str(p))
  if 'output_manifest.csv' in z.namelist():
   for r in readcsv(z,'output_manifest.csv').itertuples():
    b=z.read(r.file);need(len(b)==r.bytes and hashlib.sha256(b).hexdigest()==r.sha256,'Manifest mismatch '+r.file)
def dump(p,obj):
 p.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
def tables(doc):
 ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
 with zipfile.ZipFile(doc) as z: root=ET.fromstring(z.read('word/document.xml'))
 result=[]
 for t in root.findall('.//w:tbl',ns):
  rows=[]
  for tr in t.findall('w:tr',ns):
   rows.append([''.join(x.text or '' for x in tc.findall('.//w:t',ns)).strip() for tc in tr.findall('w:tc',ns)])
  if rows: result.append(rows)
 return result

def select(ts,head,n):
 found=[t for t in ts if t[0][:len(head)]==head]
 need(len(found)==1,'Historical table missing or ambiguous: '+str(head))
 t=found[0];need(len(t)==n+1 and all(len(r)==len(t[0]) for r in t),'Historical table dimensions mismatch')
 return pd.DataFrame(t[1:],columns=t[0])

def analyze(paths,doc):
 for k,p in paths.items():verify(p,SOURCES[k][3])
 verify(doc,DOC_SHA)
 ts=tables(doc)
 genes=select(ts,['Rank','Gene','Community','COV_vs_H log2FC'],20)
 pairs=select(ts,['Pair ID','Gene','Drug / active moiety'],30)
 final=select(ts,['Rank','Candidate drug / product','Target gene','G /40'],6)
 ledger=select(ts,['Pair ID','Drug','Gene','Evidence role'],31)
 need(genes.Gene.is_unique and pairs['Pair ID'].is_unique and final.Rank.is_unique,'Duplicate historical record')
 need(set(pairs.Gene)<=set(genes.Gene) and set(final['Target gene'])<=set(genes.Gene),'Unexpected target gene')
 # Recompute historical scores without changing evidence grades.
 for c in ['G /40','D /25','H /15','I /10','R /10','Deduction','VDGEI']:
  final[c]=pd.to_numeric(final[c].str.replace('−','-',regex=False),errors='raise')
 score=final[['G /40','D /25','H /15','I /10','R /10','Deduction']].sum(axis=1).clip(0,100)
 need(score.eq(final.VDGEI).all(),'Historical VDGEI arithmetic mismatch')
 need(final.Tier.eq(score.map(lambda s:'A' if s>=80 else 'B' if s>=70 else 'C')).all(),'Historical tier mismatch')
 with zipfile.ZipFile(paths['11D']) as z:
  feats=readcsv(z,'mrna_feature_eligibility.csv');elig=readcsv(z,'stable_edge_eligibility.csv')
 with zipfile.ZipFile(paths['15B']) as z:core=readcsv(z,'edge_evidence_core.csv.gz')
 need(len(elig)==11531 and len(core)==8968 and len(feats)==7568,'Unexpected upstream sizes')
 need(not elig.duplicated(KEY).any() and not core.duplicated(KEY).any() and feats.discovery_id.is_unique,'Duplicate upstream identifiers')
 expected=set(map(tuple,elig.loc[elig.primary_eligible==1,KEY].to_numpy()))
 need(expected==set(map(tuple,core[KEY].to_numpy())),'Eligible edge set mismatch')
 for f in FLAGS: need(core[f].isin([0,1]).all(),'Invalid flag '+f)
 need(core[FLAGS].sum().tolist()==[3092,1923,2702,1916,407,71],'Replication totals mismatch')
 need(set(genes.Gene)<=set(feats.discovery_id),'Focused genes absent from eligibility table')
 fr=feats.set_index('discovery_id'); rows=[]
 for g in genes.Gene:
  f=fr.loc[g]; e=elig[elig.mRNA_id==g]; c=core[core.mRNA_id==g]
  n=len(c); need(n==int(e.primary_eligible.sum()),'Target edge count mismatch '+g)
  r={'Gene':g,'mapping_status':str(f.status),'external_ensembl_id':str(f.external_id),'external_nonzero_subjects':f.external_nonzero_subjects,'primary_threshold_subjects':f.primary_threshold_subjects,'primary_feature_eligible':int(f.primary_eligible),'sensitivity_feature_eligible':int(f.sensitivity_eligible),'discovery_edges':len(e),'mapped_edges':int(e.both_mapped.sum()),'eligible_edges':n,'same_direction_edges':int(c.same_direction.sum())}
  r.update({k+'_edges':int(c[k].sum()) for k in FLAGS})
  r['core_and_stable_and_regulatory_edges']=int((c.core_and_stable.eq(1)&c.regulatory.eq(1)).sum())
  r['mean_aligned_rho']=float(c.aligned_rho.mean()) if n else None
  r['bh_replication_fraction']=float(c.replicated_bh.mean()) if n else None
  r['external_network_evidence']='NOT_TESTABLE' if not n else 'CONSERVATIVE_CORE' if r['conservative_core_edges'] else 'BH_REPLICATION_ONLY' if r['replicated_bh_edges'] else 'NO_BH_REPLICATION'
  rows.append(r)
 evidence=pd.DataFrame(rows)
 gene_audit=genes.merge(evidence,on='Gene',validate='one_to_one')
 pair_audit=pairs.merge(evidence,on='Gene',validate='many_to_one')
 final_audit=final.merge(evidence,left_on='Target gene',right_on='Gene',validate='many_to_one').drop(columns='Gene')
 edge_audit=elig[elig.mRNA_id.isin(genes.Gene)].merge(core,on=KEY,how='left',validate='one_to_one',indicator=True)
 # Missing replication fields are deliberately left blank for ineligible edges.
 need((edge_audit['_merge'].eq('both')==edge_audit.primary_eligible.eq(1)).all(),'Audit join mismatch')
 return gene_audit,pair_audit,final_audit,ledger,edge_audit

def run(root,paths,doc):
 out=root/'Results'/'Step17A_Drug_Target_Evidence_Audit'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True,exist_ok=False)
 s={'step':'P2-Step17A','status':'BLOCKED_OR_ERROR','script_sha256':sha(Path(__file__)),'sources':{},'errors':[]}
 dump(out/'audit_policy.json',POLICY)
 try:
  g,p,f,l,e=analyze(paths,doc)
  for name,df in [('focused_gene_evidence.csv',g),('historical_30_pair_audit.csv',p),('final_6_candidate_audit.csv',f),('historical_evidence_ledger.csv',l),('focused_target_edge_audit.csv',e)]:df.to_csv(out/name,index=False,encoding='utf-8-sig')
  s.update(status='DRUG_TARGET_AUDIT_COMPLETE_REVIEW_REQUIRED',sources={**{k:sha(v) for k,v in paths.items()},'historical_supplement':sha(doc)},historical_supplement_path=DOC_REL,focused_genes=len(g),initial_pairs=len(p),final_candidates=len(f),historical_ledger_records=len(l),focused_target_edges=len(e),genes_with_eligible_edges=int(g.eligible_edges.gt(0).sum()),genes_with_conservative_core=int(g.conservative_core_edges.gt(0).sum()),genes_with_stable_core=int(g.core_and_stable_edges.gt(0).sum()),final_candidate_gene_support=f.drop_duplicates('Target gene')[['Target gene','discovery_edges','eligible_edges','replicated_bh_edges','conservative_core_edges','core_and_stable_edges','external_network_evidence']].to_dict('records'))
 except Exception as exc:
  s['errors'].append(str(exc));(out/'traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
 dump(out/'step17a_summary.json',s)
 pd.DataFrame([{'file':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/'output_manifest.csv',index=False)
 bundle=out/'Step17A_review_bundle.zip'
 with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
  for p in sorted(out.iterdir()):
   if p.is_file() and p!=bundle:z.write(p,p.name)
 print('\n=== PHASE II / STEP 17A ===');print('Status:',s['status'])
 print('Focused genes:',s.get('focused_genes'),'| Initial pairs:',s.get('initial_pairs'),'| Final candidates:',s.get('final_candidates'))
 print('Genes with conservative core:',s.get('genes_with_conservative_core'))
 for r in s.get('final_candidate_gene_support',[]):print(r)
 if s['errors']:print('Error:',s['errors'][0])
 print('Upload:',bundle);print('Historical scores unchanged. No new pharmacological tests or Phase1 writes.')
 return s

if __name__=='__main__':
 root=Path(__file__).resolve().parents[1]
 paths={k:root/'Results'/folder/stamp/name for k,(folder,stamp,name,_) in SOURCES.items()}
 run(root,paths,root.parent/'phase1'/DOC_REL)
