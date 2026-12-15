"""Step 11C: strict identifier mapping, read-only Phase1; no expression analysis."""
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter, defaultdict
import csv, gzip, hashlib, io, json, re, traceback, zipfile

ROOT=Path(__file__).resolve().parents[1]
ARCHIVE=ROOT.parent/'phase1'
SOURCES={
 '11B':('Step11B_External_Count_Matrix_Assembly','20261214T200936_971058Z','ab34aa2a4d2e8e87c7fb08b99777e6a12e343edd247bdd15b15ec32e7de3aa6d'),
 '09A':('Step09A_Paired_Patient_Resampling','20261214T193633_180561Z','72e293607b2e3d855215bf357e4e1a97d3860f2a084fe2a62abe978c0c40109e')}
D6='GSE243219_NEW_PROJECT/05_DIFFERENTIAL_EXPRESSION/D6B_SELECTION_FREEZE_20260905_103809/'
DISC={ 'mrna':(D6+'D6B_MRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz','2b2b9a84da2e148938b53567150b885b55d7b61826def943b46b5e7036729eba',8505), 'mirna':(D6+'D6B_MIRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz','ee0b3058c9533bdba675265cf652de66baab433f8a9109fdaa6ec898369dacc7',41)}
DB='00_REUSABLE_ASSETS/04_TARGET_DATABASES/'
HGNC=DB+'HGNC/hgnc_complete_set.txt'
MIRBASE=DB+'MIRBASE_22_1/mature.fa'

def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()
def read_rows(z,n):
    return list(csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig'))))
def source(k):
    stage,run,digest=SOURCES[k]; p=ROOT/'Results'/stage/run/f'Step{k}_review_bundle.zip'
    require(sha(p)==digest,f'Step {k} bundle hash mismatch')
    z=zipfile.ZipFile(p); require(z.testzip() is None,f'Step {k} CRC error'); return p,z
def archive_path(rel):
    p=(ARCHIVE/rel).resolve(); require(p.is_relative_to(ARCHIVE.resolve()),'Invalid Phase1 path'); return p
def write(path,rows,fields):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
def dump(path,obj): path.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
def hgnc_index(path):
    symbols=defaultdict(list); aliases=defaultdict(set); ens_owner=defaultdict(set)
    with path.open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f,delimiter='\t'); require({'symbol','status','ensembl_gene_id','hgnc_id'}<=set(r.fieldnames or []),'HGNC columns unavailable')
        for x in r:
            if x['status']!='Approved': continue
            sym=x['symbol']; h=x['hgnc_id']; ids={v.strip() for v in x['ensembl_gene_id'].split('|') if v.strip()}
            require(all(re.fullmatch(r'ENSG\d+',v) for v in ids),'Unexpected Ensembl ID format')
            symbols[sym].append((h,ids))
            for v in ids: ens_owner[v].add(h)
            for field in ('alias_symbol','prev_symbol'):
                for a in x.get(field,'').split('|'):
                    if a.strip(): aliases[a.strip()].add(sym)
    require(len(symbols)>0,'No approved HGNC records'); return symbols,aliases,ens_owner

def mirbase_index(path):
    acc=defaultdict(set); names=defaultdict(set)
    with path.open(encoding='utf-8-sig') as f:
        for line in f:
            if not line.startswith('>'): continue
            a=line[1:].split()
            if len(a)>=2 and a[0].startswith('hsa-') and re.fullmatch(r'MIMAT\d+',a[1]):
                acc[a[1]].add(a[0]); names[a[0]].add(a[1])
    require(len(acc)>0,'No human mature miRBase accession records'); return acc,names

def gene_map(sym,ext,symbols,aliases,owners):
    records=symbols.get(sym,[]); candidate=''; note=''
    if not records:
        return 'unmapped_no_exact_approved_symbol','', '|'.join(sorted(aliases.get(sym,[])))
    if len(records)!=1: return 'ambiguous_approved_symbol','',''
    h,ids=records[0]; note=h
    if len(ids)!=1: return 'missing_or_ambiguous_ensembl','',note+'|'+ '|'.join(sorted(ids))
    candidate=next(iter(ids))
    if owners[candidate]!={h}: return 'ambiguous_ensembl_owner','',note+'|'+candidate
    if candidate not in ext: return 'ensembl_absent_external','',note+'|'+candidate
    return 'mapped',candidate,note

def mirna_map(ident,ext,acc,names):
    a=ident.split('|'); require(len(a)==2 and re.fullmatch(r'MIMAT\d+',a[0]),'Unexpected discovery miRNA ID: '+ident)
    accession,name=a
    canonical=acc.get(accession,set())
    if canonical!={name} or names.get(name,set())!={accession}:
        return 'accession_name_conflict','', '|'.join(sorted(canonical))
    if name not in ext:
        # Suggest lexical alternatives for human review, never use them automatically.
        base=re.sub(r'-[35]p$','',name)
        hints=sorted(x for x in ext if x==base or x.startswith(base+'-'))
        return 'exact_name_absent_external','', '|'.join(hints)
    return 'mapped',name,accession

def main():
    require(ROOT.name.lower()=='phase2' and ARCHIVE.is_dir(),'Place script in phase2/Scripts; phase1 must be adjacent')
    out=ROOT/'Results'/'Step11C_External_Identifier_Harmonization'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out.mkdir(parents=True,exist_ok=False)
    summary={'step':'P2-Step11C','status':'BLOCKED_OR_ERROR','script_sha256':sha(Path(__file__)),'sources':{k:v[2] for k,v in SOURCES.items()},'phase1_write_operations':0}
    try:
        p,z=source('11B')
        with z:
            old=json.loads(z.read('step11b_summary.json')); require(old['status']=='MATRIX_ASSEMBLY_COMPLETE_REVIEW_REQUIRED' and not old['errors'],'Step11B incomplete')
            manifest=read_rows(z,'matrix_manifest.csv'); require(len(manifest)==6 and len({r['file'] for r in manifest})==6,'Unexpected matrix manifest')
            for r in manifest:
                name=r['file']; require(Path(name).name==name,'Unsafe manifest name')
                local=p.parent/name; require(local.stat().st_size==int(r['bytes']) and sha(local)==r['sha256'],'Local Step11B file mismatch: '+name)
                if name in z.namelist(): require(hashlib.sha256(z.read(name)).hexdigest()==r['sha256'],'Bundled QC mismatch: '+name)
            ext={k:{r['feature_id']:r for r in read_rows(z,k+'_feature_qc.csv')} for k in DISC}
            require(len(ext['mrna'])==65988 and len(ext['mirna'])==2903,'External feature count mismatch')
            sample=read_rows(z,'sample_count_qc.csv'); require(len(sample)==192,'Sample QC count mismatch')
        _,z=source('09A')
        with z: edges=read_rows(z,'stable_edge_resampling.csv')
        require(len(edges)==11531 and len({(x['mRNA_id'],x['miRNA_id']) for x in edges})==11531,'Stable edge count mismatch')
        stable={'mrna':{r['mRNA_id'] for r in edges},'mirna':{r['miRNA_id'] for r in edges}}
        require(len(stable['mrna'])==4467 and len(stable['mirna'])==41,'Stable node count mismatch')
        ids={}; inputs={}
        for k,(rel,h,n) in DISC.items():
            path=archive_path(rel); require(sha(path)==h,'Frozen DE universe hash mismatch: '+k)
            with gzip.open(path,'rt',encoding='utf-8-sig',newline='') as f: vals=[r['feature_id'] for r in csv.DictReader(f)]
            require(len(vals)==n and len(set(vals))==n and stable[k]<=set(vals),'Discovery feature universe mismatch: '+k)
            ids[k]=sorted(vals); inputs[k]={'path':rel,'sha256':h}
        for k,rel in [('hgnc',HGNC),('mirbase',MIRBASE)]:
            path=archive_path(rel); inputs[k]={'path':rel,'sha256':sha(path),'bytes':path.stat().st_size}
        symbols,aliases,owners=hgnc_index(archive_path(HGNC)); acc,names=mirbase_index(archive_path(MIRBASE))
        mapped={}; summary['mapping']={}
        for k in DISC:
            rows=[]
            for ident in ids[k]:
                status,target,note=gene_map(ident,ext[k],symbols,aliases,owners) if k=='mrna' else mirna_map(ident,ext[k],acc,names)
                rows.append(dict(discovery_id=ident,stable_network_node=int(ident in stable[k]),status=status,external_id=target,annotation_or_review_hint=note,external_nonzero_subjects=ext[k][target]['nonzero_subjects'] if target else ''))
            collisions=Counter(r['external_id'] for r in rows if r['status']=='mapped')
            for r in rows:
                if r['status']=='mapped' and collisions[r['external_id']]>1:
                    r['annotation_or_review_hint']+='|collision:'+r['external_id']; r.update(status='ambiguous_many_to_one',external_id='',external_nonzero_subjects='')
            mapped[k]={r['discovery_id']:r for r in rows}; write(out/(k+'_identifier_mapping.csv'),rows,list(rows[0]))
            summary['mapping'][k]={'discovery_features':len(rows),'statuses':dict(Counter(r['status'] for r in rows)),'stable_node_statuses':dict(Counter(r['status'] for r in rows if r['stable_network_node'])),'mapped_all_zero':sum(r['status']=='mapped' and r['external_nonzero_subjects']=='0' for r in rows)}
        er=[]
        for x in edges:
            a=mapped['mrna'][x['mRNA_id']]; b=mapped['mirna'][x['miRNA_id']]
            er.append(dict(mRNA_id=x['mRNA_id'],miRNA_id=x['miRNA_id'],external_mrna=a['external_id'],external_mirna=b['external_id'],mrna_status=a['status'],mirna_status=b['status'],both_mapped=int(a['status']==b['status']=='mapped'),both_detected=int(a['status']==b['status']=='mapped' and int(a['external_nonzero_subjects'])>0 and int(b['external_nonzero_subjects'])>0)))
        write(out/'stable_edge_mapping.csv',er,list(er[0])); summary['stable_edges_both_mapped']=sum(r['both_mapped'] for r in er); summary['stable_edges_both_detected']=sum(r['both_detected'] for r in er)
        flags=[r for r in sample if r['series']=='GSE220077' and int(r['library_total_all_rows'])<1000000]
        write(out/'mirna_low_depth_review_flags.csv',flags,list(sample[0])); summary['low_depth_review_flags']=len(flags)
        summary.update(status='IDENTIFIER_AUDIT_COMPLETE_REVIEW_REQUIRED',annotation_inputs=inputs,limitations=['Exact approved HGNC symbols and unique Ensembl mappings only; aliases are review hints, not accepted mappings.','Exact mature miRBase accession/name agreement and external name match only. No arm guessing or count aggregation.','Archived annotation snapshots newly hashed, not independently authenticated against original download.','Mapped features are not yet eligible for replication until expression and sample QC rules are frozen.','Low-depth flag is descriptive, not an exclusion criterion. No expression associations calculated.'])
    except Exception as e:
        summary['error']=str(e); (out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
    dump(out/'step11c_summary.json',summary)
    bundle=out/'Step11C_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p!=bundle:z.write(p,p.name)
    print('\n=== PHASE II / STEP 11C ===');print('Status:',summary['status'])
    for k,v in summary.get('mapping',{}).items():print(k,v)
    print('Stable edges mapped:',summary.get('stable_edges_both_mapped'),'| Both detected:',summary.get('stable_edges_both_detected'))
    print('Low-depth review flags:',summary.get('low_depth_review_flags'));print('Upload:',bundle)
    if 'error' in summary:print('Error:',summary['error']);raise SystemExit(1)
    print('Identifier audit only. No sample exclusions or Phase1 writes.')
if __name__=='__main__':main()
