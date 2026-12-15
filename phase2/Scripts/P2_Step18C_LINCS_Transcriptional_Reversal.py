#!/usr/bin/env python3
"""Phase II Step 18C: descriptive landmark-only transcriptional reversal.
Read-only Phase1; no new DE fit, clinical inference, or direct target validation.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, io, json, zipfile, traceback
import numpy as np
import pandas as pd
from scipy.stats import rankdata

BUNDLE_HASH='b7fc8d9f4a6c73235c7a5cce24954fc3cc673ab31c11c17befe59dd35afdefb0'
BUNDLE_REL='Results/Step18B_LINCS_Landmark_Extraction/20261215T064145_328268Z/Step18B_review_bundle.zip'
DE_DIR='GSE243219_NEW_PROJECT/05_DIFFERENTIAL_EXPRESSION/D6_V5_PRIMARY_DE_EXECUTION_20260905_102127'
DE_HASHES={'COV_vs_H':'123fb458460eed3e2a8f3a567cc712ca3631cd06fa57ad729d6d90ed3c17ff4b','P_vs_H':'bcccf4f57160e2678b60a84f212914f3a557ebb90eca5672203a9c9284c60528','COV_vs_P':'65db0a5be534d46ae2bea2929b60688b8ba9927d39a087fb8cbe6110c3510e9e'}
DE_N={'COV_vs_H':8505,'P_vs_H':8517,'COV_vs_P':4118}
DRUGS={'Doxycycline','Sildenafil','Moclobemide'}
CELLS={'A375','HA1E','HELA','HT29','MCF7','PC3','YAPC'}
DOSES={0.04,0.12,0.37,1.11,3.33,10.0}
POLICY={'scope':'GSE70138 Level 5, 126 frozen compound signatures and 978 measured landmark genes; Phase I deferred.',
 'primary':'Negative Spearman correlation of drug z-score and COVID-minus-healthy frozen logFC across all exact common landmark gene symbols. Positive scores indicate inverse transcriptional association.',
 'context':'Sepsis-minus-healthy and COVID-minus-sepsis evaluated on same common genes; not independent specificity tests.',
 'sensitivity':'Same genes restricted to COVID-minus-healthy FDR <= 0.05, then additionally abs(logFC) >= 1. Minimum 30 genes for any scored subset.',
 'mapping':'Exact case-sensitive symbol matching only; no aliases, imputation or inferred L1000 genes.',
 'aggregation':'Median across six doses within each cell line, then median across seven cell-line medians. Report ranges and sign counts; do not select best dose or cell.',
 'inference':'Descriptive scores only. No gene-permutation p-values, no drug efficacy or direct target-expression claims, no VDGEI score changes. Correlated genes and related cell lines preclude treating signatures as independent observations.'}

def need(ok,msg):
 if not ok: raise ValueError(msg)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def readcsv(z,n):
 return pd.read_csv(io.BytesIO(z.read(n)),compression='gzip' if n.endswith('.gz') else None,keep_default_na=False)
def dump(p,obj): p.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
def load_bundle(p):
 need(sha(p)==BUNDLE_HASH,'Step18B bundle hash mismatch')
 with zipfile.ZipFile(p) as z:
  need(z.testzip() is None,'Corrupt ZIP')
  for r in readcsv(z,'output_manifest.csv').itertuples():
   b=z.read(r.file);need(len(b)==r.bytes and hashlib.sha256(b).hexdigest()==r.sha256,'Manifest mismatch '+r.file)
  s=readcsv(z,'selected_signatures.csv');g=readcsv(z,'landmark_genes.csv');m=readcsv(z,'landmark_signature_matrix.csv.gz')
  summary=json.loads(z.read('step18b_summary.json'))
 need(summary['status']=='LANDMARK_EXTRACTION_COMPLETE_REVIEW_REQUIRED' and summary['archive_sha512_verified'] is True,'Unverified upstream status')
 need(len(s)==126 and len(g)==978 and m.shape==(126,979),'Unexpected input dimensions')
 need(s.sig_id.is_unique and g.gene_id.is_unique and g.gene_symbol.is_unique,'Duplicate identifiers')
 need(list(m.sig_id)==list(s.sig_id) and list(m.columns[1:])==list(g.gene_id.astype(str)),'Matrix alignment mismatch')
 need(g.landmark.eq(1).all() and set(s.candidate)==DRUGS and set(s.cell_id)==CELLS,'Unexpected gene/drug/cell identities')
 need(s.release.eq('GSE70138').all() and s.pert_type.eq('trt_cp').all() and s.pert_time.eq('24 h').all(),'Unexpected perturbation metadata')
 s=s.copy();s['dose_uM']=s.pert_dose.str.extract(r'^([0-9.]+) um$',expand=False).astype(float)
 need(set(s.dose_uM)==DOSES and not s.duplicated(['candidate','cell_id','dose_uM']).any(),'Unbalanced or duplicated signature design')
 need(np.isfinite(m.iloc[:,1:].to_numpy(dtype=float)).all(),'Nonfinite expression values')
 return s,g,m

def load_de(archive):
 out={}
 for c,h in DE_HASHES.items():
  p=archive/DE_DIR/f'D6_MRNA_{c}_FULL_RESULTS.csv.gz'
  need(sha(p)==h,'Frozen DE hash mismatch: '+c)
  d=pd.read_csv(p,dtype={'feature_id':str},keep_default_na=False)
  need(len(d)==15083 and d.feature_id.is_unique and {'feature_id','logFC','FDR'}<=set(d.columns),'DE table schema mismatch: '+c)
  d=d.set_index('feature_id')
  for k in ['logFC','FDR']:d[k]=pd.to_numeric(d[k],errors='raise')
  need(np.isfinite(d[['logFC','FDR']].to_numpy()).all() and d.FDR.between(0,1).all(),'Invalid DE values: '+c)
  need(int(d.FDR.le(.05).sum())==DE_N[c],'DE count mismatch: '+c)
  out[c]=d
 need(all(set(d.index)==set(out['COV_vs_H'].index) for d in out.values()),'DE feature sets differ')
 return out

def analyze(s,g,m,de):
 # Select once from frozen discovery results, without inspecting drug scores.
 gene=g.copy();gene['gene_id']=gene.gene_id.astype(str)
 gene['common']=gene.gene_symbol.isin(set.intersection(*(set(d.index) for d in de.values())))
 for c,d in de.items():
  gene[c+'_logFC']=gene.gene_symbol.map(d.logFC);gene[c+'_FDR']=gene.gene_symbol.map(d.FDR)
 gene['cov_de']=gene.common & gene.COV_vs_H_FDR.le(.05)
 gene['cov_de_effect']=gene.cov_de & gene.COV_vs_H_logFC.abs().ge(1)
 need(int(gene.common.sum())>=30,'Too few exact common landmark genes')
 rows=[];skips=[]
 for subset in ['common','cov_de','cov_de_effect']:
  gg=gene.loc[gene[subset]];n=len(gg)
  if n<30:
   skips.append({'subset':subset,'genes':n,'reason':'fewer than 30 genes'});continue
  y=m[gg.gene_id.tolist()].to_numpy(dtype=float)
  yr=rankdata(y,axis=1);yr-=yr.mean(axis=1,keepdims=True)
  yn=np.linalg.norm(yr,axis=1);need((yn>0).all(),'Constant drug signature')
  for c in DE_HASHES:
   x=gg[c+'_logFC'].to_numpy(dtype=float);xr=rankdata(x);xr-=xr.mean();norm=np.linalg.norm(xr);need(norm>0,'Constant DE signature')
   rev=-(yr@xr)/(yn*norm)
   nz=(x[None,:]!=0)&(y!=0)
   den=nz.sum(axis=1);opp=((x[None,:]*y<0)&nz).sum(axis=1)
   for i,r in enumerate(s.itertuples()):
    rows.append({'subset':subset,'contrast':c,'genes':n,'candidate':r.candidate,'target':r.target,'sig_id':r.sig_id,'cell_id':r.cell_id,'dose_uM':r.dose_uM,'time_h':24,'reversal_score':float(rev[i]),'opposite_sign_fraction':float(opp[i]/den[i]) if den[i] else None,'nonzero_pairs':int(den[i])})
 scores=pd.DataFrame(rows);need(not scores.duplicated(['subset','contrast','sig_id']).any(),'Duplicate score records')
 cell=scores.groupby(['subset','contrast','candidate','cell_id'],as_index=False).agg(genes=('genes','first'),signatures=('sig_id','size'),median_reversal=('reversal_score','median'),min_reversal=('reversal_score','min'),max_reversal=('reversal_score','max'),positive_signatures=('reversal_score',lambda v:int((v>0).sum())))
 need(cell.signatures.eq(6).all(),'Incomplete cell-line dose groups')
 drug=cell.groupby(['subset','contrast','candidate'],as_index=False).agg(genes=('genes','first'),cell_lines=('cell_id','size'),median_cell_reversal=('median_reversal','median'),min_cell_median=('median_reversal','min'),max_cell_median=('median_reversal','max'),positive_cell_medians=('median_reversal',lambda v:int((v>0).sum())),positive_signatures=('positive_signatures','sum'))
 need(drug.cell_lines.eq(7).all(),'Incomplete drug cell-line groups')
 return gene,scores,cell,drug,skips

def run(root):
 out=root/'Results'/'Step18C_LINCS_Transcriptional_Reversal'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True,exist_ok=False)
 summary={'step':'P2-Step18C','status':'BLOCKED_OR_ERROR','errors':[],'script_sha256':sha(Path(__file__)),'step18b_bundle_sha256':BUNDLE_HASH,'phase1_de_sha256':DE_HASHES}
 dump(out/'analysis_policy.json',POLICY)
 try:
  s,g,m=load_bundle(root/BUNDLE_REL);de=load_de(root.parent/'phase1')
  gene,scores,cell,drug,skips=analyze(s,g,m,de)
  for name,df in [('landmark_de_alignment.csv',gene),('signature_reversal_scores.csv',scores),('cell_line_reversal_summary.csv',cell),('drug_reversal_summary.csv',drug)]:df.to_csv(out/name,index=False,encoding='utf-8-sig')
  summary.update(status='REVERSAL_ANALYSIS_COMPLETE_REVIEW_REQUIRED',common_landmarks=int(gene.common.sum()),cov_de_landmarks=int(gene.cov_de.sum()),cov_de_effect_landmarks=int(gene.cov_de_effect.sum()),signature_scores=len(scores),skipped_subsets=skips,primary_drug_results=drug[(drug.subset=='common')&(drug.contrast=='COV_vs_H')].to_dict('records'))
 except Exception as e:
  summary['errors'].append(f'{type(e).__name__}: {e}');(out/'traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
 dump(out/'step18c_summary.json',summary)
 pd.DataFrame([{'file':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/'output_manifest.csv',index=False,encoding='utf-8-sig')
 bundle=out/'Step18C_review_bundle.zip'
 with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
  for p in sorted(out.iterdir()):
   if p.is_file() and p!=bundle:z.write(p,p.name)
 print('\n=== PHASE II / STEP 18C ===');print('Status:',summary['status']);print('Common landmarks:',summary.get('common_landmarks'),'| Scores:',summary.get('signature_scores'))
 for row in summary.get('primary_drug_results',[]):print(row)
 if summary['errors']:print('Errors:',summary['errors'])
 print('Upload:',bundle);print('Descriptive landmark reversal only; no clinical claims or Phase1 writes.')
 return summary

if __name__=='__main__':run(Path(__file__).resolve().parents[1])
