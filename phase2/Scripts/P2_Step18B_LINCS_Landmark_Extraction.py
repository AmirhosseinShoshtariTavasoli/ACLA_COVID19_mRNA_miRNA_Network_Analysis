"""Phase II Step 18B: frozen GSE70138 Level 5 acquisition and landmark extraction.
No reversal scores, inferred target expression, VDGEI changes or Phase1 access.
Requires numpy, h5py. Run from phase2 using py -3.12 Scripts/<filename>.
"""
import csv, gzip, hashlib, io, json, re, shutil, urllib.request, zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = 'https://ftp.ncbi.nlm.nih.gov/geo/series/GSE70nnn/GSE70138/suppl/'
NAME = 'GSE70138_Broad_LINCS_Level5_COMPZ_n118050x12328_2017-03-06.gctx.gz'
SUMS = 'GSE70138_SHA512SUMS.txt.gz'
GENE = 'GSE70138_Broad_LINCS_gene_info_2017-03-06.txt.gz'
# Fixed before reading any expression values. Phase I deferred for resource reasons.
IDENTITIES = {'2': ('BRD-A08545410','doxycycline','VXVNYCRICCVPTD-MULYGRJNSA-N'),
              '5': ('BRD-K79759585','sildenafil','BNRNXUUZRGQAQC-UHFFFAOYSA-N'),
              '6': ('BRD-K07237224','moclobemide','YHXISWVBGDMDLQ-UHFFFAOYSA-N')}

def digest(p, algo='sha256'):
    h=hashlib.new(algo)
    with p.open('rb') as f:
        for b in iter(lambda:f.read(8*1024*1024),b''): h.update(b)
    return h.hexdigest()

def rows(b): return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
def csv_out(p, data, fields):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(data)

def upstream():
    for p in sorted((ROOT/'Results'/'Step18A_LINCS_Perturbation_Feasibility').glob('*/Step18A_review_bundle.zip'),reverse=True):
        with zipfile.ZipFile(p) as z:
            if z.testzip(): raise ValueError('Step18A ZIP CRC failure')
            s=json.loads(z.read('step18a_summary.json'))
            if s['status']!='PERTURBATION_METADATA_COMPLETE_REVIEW_REQUIRED': continue
            for m in rows(z.read('output_manifest.csv')):
                b=z.read(m['file'])
                if len(b)!=int(m['bytes']) or hashlib.sha256(b).hexdigest()!=m['sha256']: raise ValueError('Step18A manifest mismatch: '+m['file'])
            sig=[x for x in rows(z.read('matched_signature_metadata.csv')) if x['release']=='GSE70138']
            pert=[x for x in rows(z.read('matched_perturbagens.csv')) if x['release']=='GSE70138']
            if len(pert)!=3: raise ValueError('Unexpected Phase II perturbagen count')
            for x in pert:
                pid,name,key=IDENTITIES[x['rank']]
                if (x['pert_id'],x['pert_iname'],json.loads(x['raw_annotation_json'])['inchi_key'])!=(pid,name,key) or x['pert_type']!='trt_cp': raise ValueError('Perturbagen identity mismatch')
            if len(sig)!=126 or len({x['sig_id'] for x in sig})!=126 or Counter(x['rank'] for x in sig)!=Counter({'2':42,'5':42,'6':42}): raise ValueError('Unexpected signature counts')
            for x in sig:
                if (x['pert_id'],x['pert_iname'])!=IDENTITIES[x['rank']][:2] or x['pert_type']!='trt_cp' or x['match_source']!='id_and_name': raise ValueError('Signature identity mismatch')
            gene=ROOT/s['raw_metadata_directory']/GENE
            source=next(x for x in s['sources'] if x['file']==GENE)
            if digest(gene)!=source['sha256']: raise ValueError('Gene metadata hash mismatch')
            return p,sig,gene
    raise FileNotFoundError('Successful Step18A bundle not found')

def landmark_rows(gene):
    with gzip.open(gene,'rt',encoding='utf-8-sig',newline='') as f:
        r=list(csv.DictReader(f,delimiter='\t'))
    if len(r)!=12328 or len({x['pr_gene_id'] for x in r})!=12328: raise ValueError('Unexpected gene metadata count or IDs')
    lm=[{'gene_id':x['pr_gene_id'],'gene_symbol':x['pr_gene_symbol'],'landmark':'1'} for x in r if x['pr_is_lm']=='1']
    if len(lm)!=978 or len({x['gene_symbol'] for x in lm})!=978: raise ValueError('Unexpected landmark counts or symbols')
    return lm

def expected_sha512(path):
    # Accept GNU sha512sum or BSD SHA512 format, exact source basename only.
    with gzip.open(path,'rt',encoding='utf-8-sig') as f: text=f.read()
    hashes=[]
    for line in text.splitlines():
        m=re.fullmatch(r'\s*([0-9a-fA-F]{128})\s+\*?(.+?)\s*',line)
        if m and m.group(2).replace('\\','/').split('/')[-1]==NAME: hashes.append(m.group(1).lower())
        m=re.fullmatch(r'\s*SHA512\s*\((.*?)\)\s*=\s*([0-9a-fA-F]{128})\s*',line)
        if m and m.group(1).replace('\\','/').split('/')[-1]==NAME: hashes.append(m.group(2).lower())
    if len(set(hashes))!=1: raise ValueError('No unique published SHA512 for exact Level 5 filename')
    return hashes[0]

def request(url,headers=None):
    return urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Phase2Research/1.0','Accept-Encoding':'identity',**(headers or {})}),timeout=180)

def download(path, expected):
    if path.exists():
        if digest(path,'sha512')!=expected: raise ValueError('Existing archive checksum mismatch; move it aside before retrying')
        return
    part=path.with_name(path.name+'.part'); start=part.stat().st_size if part.exists() else 0
    # A previous transfer may have completed before interruption.
    if start and digest(part,'sha512')==expected: part.replace(path); return
    with request(BASE+NAME,{'Range':f'bytes={start}-'} if start else {}) as r:
        status=r.status
        if status==206:
            m=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',r.headers.get('Content-Range',''))
            if not m or int(m.group(1))!=start or int(m.group(2))+1!=int(m.group(3)): raise ValueError('Unexpected partial-response range')
            total=int(m.group(3)); mode='ab'
        elif status==200:
            start=0; mode='wb'; total=int(r.headers.get('Content-Length') or 0)
        else: raise ValueError(f'Unexpected HTTP status {status}')
        done=start; mark=done//(256*1024**2)
        with part.open(mode) as f:
            while True:
                b=r.read(8*1024**2)
                if not b: break
                f.write(b); done+=len(b)
                if done//(256*1024**2)>mark:
                    mark=done//(256*1024**2); print(f'Downloaded {done/1e9:.2f} GB',flush=True)
        if total and done!=total: raise IOError(f'Incomplete download: {done}/{total}')
    if digest(part,'sha512')!=expected: raise ValueError('Downloaded checksum mismatch; partial file retained for inspection')
    part.replace(path)

def extract(gctx, signatures, lm, output, expected_shape=(118050,12328)):
    import h5py, numpy as np
    def dec(x): return x.decode('utf-8') if isinstance(x,bytes) else str(x)
    with h5py.File(gctx,'r') as h:
        gene_ids=[dec(x) for x in h['/0/META/ROW/id'][:].reshape(-1)]
        sig_ids=[dec(x) for x in h['/0/META/COL/id'][:].reshape(-1)]
        d=h['/0/DATA/0/matrix']
        if (len(sig_ids),len(gene_ids))!=expected_shape or len(set(gene_ids))!=len(gene_ids) or len(set(sig_ids))!=len(sig_ids): raise ValueError('Unexpected GCTX dimension or duplicate IDs')
        gi={x:i for i,x in enumerate(gene_ids)}; si={x:i for i,x in enumerate(sig_ids)}
        if any(x['gene_id'] not in gi for x in lm) or any(x['sig_id'] not in si for x in signatures): raise ValueError('Required landmark or signature missing from GCTX')
        idx=np.array([gi[x['gene_id']] for x in lm]); order=np.argsort(idx); inverse=np.argsort(order)
        if d.shape==expected_shape: orientation='signature_by_gene'
        elif d.shape==expected_shape[::-1]: orientation='gene_by_signature'
        else: raise ValueError('Unexpected matrix shape')
        with gzip.open(output,'wt',encoding='utf-8',newline='') as f:
            w=csv.writer(f); w.writerow(['sig_id']+[x['gene_id'] for x in lm])
            for x in signatures:
                j=si[x['sig_id']]
                v=np.asarray(d[j,idx[order]] if orientation=='signature_by_gene' else d[idx[order],j])[inverse]
                if v.shape!=(len(lm),) or not np.isfinite(v).all() or np.any(v==-666): raise ValueError('Nonfinite or missing-value sentinel in selected landmark signature')
                w.writerow([x['sig_id']]+[format(float(a),'.9g') for a in v])
        return {'source_matrix_shape':list(d.shape),'orientation':orientation,'signatures':len(signatures),'landmarks':len(lm),'finite_values':len(signatures)*len(lm)}

def main():
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out=ROOT/'Results'/'Step18B_LINCS_Landmark_Extraction'/stamp; out.mkdir(parents=True,exist_ok=False)
    cache=ROOT/'Data'/'Step18B_LINCS_GSE70138'; cache.mkdir(parents=True,exist_ok=True)
    summary={'step':'P2-Step18B','status':'BLOCKED_OR_ERROR','errors':[],'script_sha256':digest(Path(__file__)), 'release':'GSE70138','source_url':BASE+NAME,'checksum_url':BASE+SUMS,'scope':'126 frozen Phase II signatures, 978 landmark genes only; Phase I deferred; no scoring or inferred target expression'}
    try:
        import h5py, numpy
        summary['versions']={'h5py':h5py.__version__,'numpy':numpy.__version__}
        p,sig,gene=upstream(); summary['step18a_bundle_sha256']=digest(p); summary['gene_metadata_sha256']=digest(gene)
        lm=landmark_rows(gene); csv_out(out/'landmark_genes.csv',lm,['gene_id','gene_symbol','landmark']); csv_out(out/'selected_signatures.csv',sig,list(sig[0]))
        gz=cache/NAME; uncompressed=cache/NAME[:-3]; sums=cache/SUMS
        if shutil.disk_usage(cache).free<15_000_000_000 and not (gz.exists() and uncompressed.exists()): raise OSError('Need at least 15 GB free before acquisition/decompression')
        # Refresh the authoritative checksum listing before verifying the matrix.
        with request(BASE+SUMS) as r: b=r.read(1024*1024+1)
        if len(b)>1024*1024: raise ValueError('Unexpected checksum listing size')
        sums.write_bytes(b); expected=expected_sha512(sums); summary['published_sha512']=expected
        print('Acquiring GSE70138 Level 5 archive (GEO lists 5.0 GB)...',flush=True); download(gz,expected)
        summary['archive_bytes']=gz.stat().st_size; summary['archive_sha512_verified']=True; summary['archive_sha256']=digest(gz)
        # Decompress to a temporary file then rename only after gzip CRC passes.
        # Recreate from the verified compressed source to avoid trusting a stale unpacked file.
        temp=uncompressed.with_name(uncompressed.name+'.part')
        if uncompressed.exists(): uncompressed.unlink()  # only this script's derived cache
        print('Decompressing verified archive...',flush=True)
        with gzip.open(gz,'rb') as src,temp.open('wb') as dst: shutil.copyfileobj(src,dst,8*1024**2)
        temp.replace(uncompressed); summary['uncompressed_sha256']=digest(uncompressed)
        print('Extracting frozen signatures and landmark genes...',flush=True)
        summary['extraction']=extract(uncompressed,sig,lm,out/'landmark_signature_matrix.csv.gz')
        summary['status']='LANDMARK_EXTRACTION_COMPLETE_REVIEW_REQUIRED'
    except Exception as e: summary['errors'].append(f'{type(e).__name__}: {e}')
    (out/'step18b_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    csv_out(out/'output_manifest.csv',[{'file':x.name,'bytes':x.stat().st_size,'sha256':digest(x)} for x in sorted(out.iterdir()) if x.is_file()],['file','bytes','sha256'])
    bundle=out/'Step18B_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
        for x in sorted(out.iterdir()):
            if x!=bundle: z.write(x,x.name)
    print('\n=== PHASE II / STEP 18B ==='); print('Status:',summary['status']); print('Extraction:',summary.get('extraction')); print('Errors:',summary['errors']); print('Upload:',bundle); print('No reversal scoring or Phase1 access.')
    return 0 if not summary['errors'] else 1

if __name__=='__main__': raise SystemExit(main())
