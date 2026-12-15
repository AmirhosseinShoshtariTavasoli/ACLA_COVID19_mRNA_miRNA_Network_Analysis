"""Phase II Step 18A: metadata-only feasibility of frozen six drug candidates.
No expression values, efficacy estimates, new VDGEI scores or Phase1 access.
Run from phase2 using py -3.12 Scripts/P2_Step18A_LINCS_Perturbation_Feasibility_v2.py.
v2: fix exact capitalization of rank-1 historical candidate and report mismatches explicitly.
"""
import csv, gzip, hashlib, io, json, re, shutil, urllib.request, zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
EXPECTED='DRUG_TARGET_AUDIT_COMPLETE_REVIEW_REQUIRED'
RELEASES={
 'GSE92742': {'pert':'GSE92742_Broad_LINCS_pert_info.txt.gz','sig':'GSE92742_Broad_LINCS_sig_info.txt.gz','gene':'GSE92742_Broad_LINCS_gene_info.txt.gz'},
 'GSE70138': {'pert':'GSE70138_Broad_LINCS_pert_info.txt.gz','sig':'GSE70138_Broad_LINCS_sig_info_2017-03-06.txt.gz','gene':'GSE70138_Broad_LINCS_gene_info_2017-03-06.txt.gz'}}
# Exact normalized names only; salts/products retained in metadata as distinct identities.
ALIASES={1:['alpha1-proteinase inhibitor (human; Prolastin-C)','prolastin-c','prolastin','alpha-1-proteinase inhibitor','alpha1-proteinase inhibitor','alpha-1-antitrypsin','alpha1-antitrypsin'],2:['doxycycline','doxycycline hyclate','doxycycline hydrochloride','doxycycline monohydrate'],3:['sivelestat','sivelestat sodium','sivelestat sodium hydrate'],4:['erdosteine'],5:['sildenafil','sildenafil citrate'],6:['moclobemide']}

def sha(b): return hashlib.sha256(b).hexdigest()
def filehash(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for x in iter(lambda:f.read(1024*1024),b''): h.update(x)
 return h.hexdigest()
def norm(s): return re.sub(r'[^a-z0-9]+','',str(s).lower())
def csv_bytes(b): return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
def write_csv(p,rows,fields):
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(rows)
def field(row,*names):
 return next((row[n] for n in names if n in row),'')
def require_columns(headers,groups):
 for alternatives in groups:
  if not any(n in headers for n in alternatives): raise ValueError(f'Missing expected column {alternatives}; found {headers}')
def read_tsv(p):
 with gzip.open(p,'rt',encoding='utf-8-sig',newline='') as f:
  r=csv.DictReader(f,delimiter='\t'); headers=r.fieldnames or []
  rows=[]
  for row in r:
   if None in row or any(v is None for v in row.values()): raise ValueError(f'Malformed row in {p.name}')
   rows.append(row)
 return headers,rows

def acquire(path,url):
 # Download once to a unique run directory; never silently reuse unverified bytes.
 req=urllib.request.Request(url,headers={'User-Agent':'Phase2ResearchMetadataAudit/1.0'})
 with urllib.request.urlopen(req,timeout=120) as r, path.open('wb') as f: shutil.copyfileobj(r,f)
 return {'file':path.name,'url':url,'bytes':path.stat().st_size,'sha256':filehash(path)}

def upstream():
 paths=sorted((ROOT/'Results'/'Step17A_Drug_Target_Evidence_Audit').glob('*/Step17A_review_bundle.zip'),reverse=True)
 for p in paths:
  with zipfile.ZipFile(p) as z:
   if z.testzip(): raise ValueError('Upstream ZIP CRC failure')
   s=json.loads(z.read('step17a_summary.json'))
   if s['status']!=EXPECTED: continue
   for m in csv_bytes(z.read('output_manifest.csv')):
    b=z.read(m['file'])
    if len(b)!=int(m['bytes']) or sha(b)!=m['sha256']: raise ValueError('Upstream manifest mismatch: '+m['file'])
   drugs=csv_bytes(z.read('final_6_candidate_audit.csv'))
   if len(drugs)!=6 or {int(r['Rank']) for r in drugs}!=set(ALIASES): raise ValueError('Unexpected frozen candidate set')
   expected=[('Alpha1-proteinase inhibitor (human; Prolastin-C)','ELANE'),('Doxycycline','MMP8'),('Sivelestat sodium hydrate','ELANE'),('Erdosteine','ELANE'),('Sildenafil','ARG1'),('Moclobemide','MAOA')]
   observed=[(r['Candidate drug / product'],r['Target gene']) for r in sorted(drugs,key=lambda r:int(r['Rank']))]
   if observed!=expected: raise ValueError(f'Candidate identity mismatch: expected {expected!r}; observed {observed!r}')
   return p,drugs
 raise FileNotFoundError('No successful Step17A review bundle in Results')

PERT_FIELDS=['release','rank','candidate','target','pert_id','pert_iname','pert_type','match_source','raw_annotation_json']
SIG_FIELDS=['release','rank','candidate','target','sig_id','pert_id','pert_iname','pert_type','cell_id','pert_dose','pert_dose_unit','pert_time','pert_time_unit','match_source','raw_metadata_json']
GENE_FIELDS=['release','target','gene_id','gene_symbol','landmark','raw_annotation_json']
COVER_FIELDS=['release','rank','candidate','target','matched_perturbagens','matching_signature_records','unique_signature_ids','unique_cells','target_gene_records','target_landmark_status','status']

def screen(release,drugs,ph,pr,sh,sr,gh,gr):
 require_columns(ph,[('pert_id',),('pert_iname','pert_name')]); require_columns(sh,[('sig_id',),('pert_id',),('pert_iname','pert_name'),('pert_type',),('cell_id',)])
 require_columns(gh,[('pr_gene_id','gene_id','entrez_id'),('pr_gene_symbol','gene_symbol','symbol')])
 outp=[]; outs=[]; outg=[]; cov=[]
 for target in sorted({d['Target gene'] for d in drugs}):
  for r in gr:
   if field(r,'pr_gene_symbol','gene_symbol','symbol').strip()==target:
    outg.append(dict(release=release,target=target,gene_id=field(r,'pr_gene_id','gene_id','entrez_id'),gene_symbol=target,landmark=field(r,'pr_is_lm','is_lm','is_landmark'),raw_annotation_json=json.dumps(r,sort_keys=True)))
 for d in drugs:
  rank=int(d['Rank']); candidate=d['Candidate drug / product']; target=d['Target gene']; aliases={norm(a) for a in ALIASES[rank]}
  ids=set(); matches=[]; signatures=[]
  for r in pr:
   name=field(r,'pert_iname','pert_name'); pid=r['pert_id'].strip()
   if norm(name) in aliases and pid and pid!='-666':
    ids.add(pid); matches.append(dict(release=release,rank=rank,candidate=candidate,target=target,pert_id=pid,pert_iname=name,pert_type=field(r,'pert_type'),match_source='pert_info_exact_normalized_name',raw_annotation_json=json.dumps(r,sort_keys=True)))
  for r in sr:
   pid=r['pert_id'].strip(); name=field(r,'pert_iname','pert_name'); direct=norm(name) in aliases; linked=pid in ids
   if not (direct or linked): continue
   signatures.append(dict(release=release,rank=rank,candidate=candidate,target=target,sig_id=r['sig_id'],pert_id=pid,pert_iname=name,pert_type=r['pert_type'],cell_id=r['cell_id'],pert_dose=field(r,'pert_dose','pert_idose'),pert_dose_unit=field(r,'pert_dose_unit'),pert_time=field(r,'pert_time','pert_itime'),pert_time_unit=field(r,'pert_time_unit'),match_source='id_and_name' if direct and linked else 'id_only_review' if linked else 'signature_name_only_review',raw_metadata_json=json.dumps(r,sort_keys=True)))
  genes=[r for r in outg if r['target']==target]
  # Metadata hits are not validated chemical equivalence, or proof of matrix membership.
  cov.append(dict(release=release,rank=rank,candidate=candidate,target=target,matched_perturbagens=len(ids),matching_signature_records=len(signatures),unique_signature_ids=len({r['sig_id'] for r in signatures if r['sig_id']}),unique_cells=len({r['cell_id'] for r in signatures if r['cell_id'] not in ('','-666')}),target_gene_records=len(genes),target_landmark_status=';'.join(sorted({r['landmark'] for r in genes})),status='SIGNATURE_METADATA_FOUND_IDENTITY_REVIEW_REQUIRED' if signatures else 'PERTURBAGEN_ONLY_NO_SIGNATURE_MATCH' if ids else 'NO_EXACT_NAME_MATCH_IN_RELEASE'))
  outp.extend(matches); outs.extend(signatures)
 return outp,outs,outg,cov

def main():
 stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out=ROOT/'Results'/'Step18A_LINCS_Perturbation_Feasibility'/stamp; out.mkdir(parents=True,exist_ok=False)
 raw=ROOT/'Data'/'Step18A_LINCS_metadata'/stamp; raw.mkdir(parents=True,exist_ok=False)
 summary={'step':'P2-Step18A','script_revision':'v2','status':'BLOCKED_OR_ERROR','script_sha256':filehash(Path(__file__)),'errors':[],'releases':{},'sources':[]}
 p_rows=[]; s_rows=[]; g_rows=[]; coverage=[]
 policy={'scope':'Metadata-only screen of six frozen candidates in GEO GSE92742 and GSE70138, no perturbation expression values.', 'aliases':ALIASES,'identity_policy':'Exact normalized names or linked perturbagen ID; salts and protein products require identity review. No fuzzy matches or mechanism substitutions. No hit is not proof of no data outside these releases. Signature IDs require matrix membership verification in a later step. Gene annotation presence is not direct measurement; inspect landmark flag. No pharmacological or efficacy claim.'}
 (out/'screen_policy.json').write_text(json.dumps(policy,indent=2),encoding='utf-8')
 try:
  p,drugs=upstream(); summary['step17a_bundle_sha256']=filehash(p)
  for release,files in RELEASES.items():
   folder=release[:-3]+'nnn'; tables={}
   for kind,name in files.items():
    path=raw/name; url=f'https://ftp.ncbi.nlm.nih.gov/geo/series/{folder}/{release}/suppl/{name}'
    print(f'{release}: downloading {kind} metadata',flush=True)
    summary['sources'].append(acquire(path,url)); tables[kind]=read_tsv(path)
   pp,ss,gg,cc=screen(release,drugs,*tables['pert'],*tables['sig'],*tables['gene'])
   p_rows.extend(pp); s_rows.extend(ss); g_rows.extend(gg); coverage.extend(cc)
   summary['releases'][release]={'metadata_rows':{k:len(v[1]) for k,v in tables.items()},'columns':{k:v[0] for k,v in tables.items()},'candidates_with_signature_metadata':sum(r['matching_signature_records']>0 for r in cc)}
   for r in cc: print(release,r['candidate'],r['matching_signature_records'],'signature records',r['target_landmark_status'],flush=True)
  summary['status']='PERTURBATION_METADATA_COMPLETE_REVIEW_REQUIRED'
 except Exception as e:
  summary['errors'].append(f'{type(e).__name__}: {e}')
 for name,rows,fields in [('matched_perturbagens.csv',p_rows,PERT_FIELDS),('matched_signature_metadata.csv',s_rows,SIG_FIELDS),('target_gene_coverage.csv',g_rows,GENE_FIELDS),('candidate_release_coverage.csv',coverage,COVER_FIELDS)]: write_csv(out/name,rows,fields)
 summary['coverage']=coverage; summary['raw_metadata_directory']=str(raw.relative_to(ROOT)); (out/'step18a_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
 files=sorted(out.iterdir()); write_csv(out/'output_manifest.csv',[{'file':f.name,'bytes':f.stat().st_size,'sha256':filehash(f)} for f in files],['file','bytes','sha256'])
 bundle=out/'Step18A_review_bundle.zip'
 with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
  for f in sorted(out.iterdir()):
   if f!=bundle: z.write(f,f.name)
 print('\n=== PHASE II / STEP 18A ==='); print('Status:',summary['status']); print('Candidate-release records:',len(coverage),'| Matched signatures:',len(s_rows)); print('Errors:',summary['errors']); print('Upload:',bundle); print('Metadata only; no expression scores, clinical claims or Phase1 access.')

if __name__=='__main__': main()
