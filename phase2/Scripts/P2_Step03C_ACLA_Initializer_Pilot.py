#!/usr/bin/env python3
"""Fixed five-seed diagnostic of original A-CLA versus its own initializer.
No tuning, no signed optimization, no Phase1 writes. Run from Phase2/Scripts.
"""
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
import csv, hashlib, json, math, os, shutil, statistics, subprocess, sys, traceback, zipfile

SEEDS = [0, 1, 2, 3, 4]
PARAMS = dict(iterations=200, alpha0=0.20, alpha_min=0.01, global_w=0.35, patience=10)
VERSIONS = {'python':'3.12.3','numpy':'1.26.4','pandas':'2.2.2','networkx':'3.4.2','python-louvain':'0.16'}
BASE = 'GSE243219_NEW_PROJECT/09_ACLA/D10H_R2_CORRECTED_ORIGINAL_ACLA_RECONCILIATION_TOPOLOGY_FREEZE_20260906_180940/'
FILES = {
 'source.py': (BASE+'A-CLA.02.01.Modularity.PUBLICATION_PROVENANCE_COPY.py','ee3c3b735ba6593d5a6af155e599403e697f498b290dc75a39ff0e3ab90b07de'),
 'adjacency.csv': (BASE+'D10H_ACLA_INPUT_ADJACENCY.csv','51dd8e6d5bfcec0dfef48be679878677e52d5a4de6eea3f7b2f6ef88a85558ee')}
PROBE = """import json,platform,importlib.metadata as m
import numpy,pandas,networkx,community
print(json.dumps(dict(python=platform.python_version(), **{p:m.version(p) for p in ['numpy','pandas','networkx','python-louvain']})))"""
WORKER = r'''import importlib.util,sys,random,json,time
from pathlib import Path
import numpy as np
import networkx as nx
seed=int(sys.argv[1]); mode=sys.argv[2]; dest=Path(sys.argv[3]); params=json.loads(sys.argv[4])
spec=importlib.util.spec_from_file_location('published_acla_exact',Path('source.py'))
m=importlib.util.module_from_spec(spec); sys.modules[spec.name]=m; spec.loader.exec_module(m)
assert m.HAS_LOUVAIN
G=m.make_graph(m.load_adjacency(Path('adjacency.csv')),True)
random.seed(seed); np.random.seed(seed)
t=time.perf_counter()
if mode=='louvain':
    labels=m.louvain_init(G)
    elapsed=time.perf_counter()-t
    reported_q=None
elif mode=='acla':
    labels,comms,reported_q=m.acla_modularity(G,seed=seed,**params)
    elapsed=time.perf_counter()-t
else: raise ValueError(mode)
q=nx.algorithms.community.modularity(G,m.partition_to_communities(labels),weight=None)
if reported_q is not None and abs(q-reported_q)>1e-10: raise RuntimeError('Modularity disagreement')
if set(labels)!=set(G): raise RuntimeError('Node mismatch')
dest.write_text(json.dumps(dict(seed=seed,mode=mode,nodes=len(G),edges=G.number_of_edges(),communities=len(set(labels.values())),modularity=q,elapsed_seconds=elapsed,labels={str(k):int(v) for k,v in labels.items()}),indent=2,allow_nan=False),encoding='utf-8')
'''

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()

def dump(p,d): p.write_text(json.dumps(d,indent=2,allow_nan=False),encoding='utf-8')

def metrics(a,b):
 if set(a)!=set(b) or not a: raise ValueError('Different or empty node sets')
 n=len(a); ca=Counter(a.values()); cb=Counter(b.values()); cab=Counter((a[k],b[k]) for k in a)
 c2=lambda x:x*(x-1)/2
 s=sum(map(c2,cab.values())); sa=sum(map(c2,ca.values())); sb=sum(map(c2,cb.values())); total=c2(n)
 expected=sa*sb/total if total else 0; den=(sa+sb)/2-expected
 ha=-sum(v/n*math.log(v/n) for v in ca.values()); hb=-sum(v/n*math.log(v/n) for v in cb.values())
 mi=sum(v/n*math.log(v*n/(ca[i]*cb[j])) for (i,j),v in cab.items())
 exact=len(cab)==len(ca)==len(cb)
 return {'ARI':1.0 if exact else ((s-expected)/den if den else 0.0),'NMI':1.0 if exact else (2*mi/(ha+hb) if ha+hb else 0.0),'exact_partition':exact}

def main():
 root=Path(__file__).resolve().parent.parent; archive=root.parent/'phase1'
 if not archive.is_dir(): raise SystemExit('Phase1 archive missing')
 out=root/'Results'/'Step03C_ACLA_Initializer_Pilot'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out.mkdir(parents=True)
 summary={'step':'P2-Step03C','status':'BLOCKED_OR_ERROR','seeds':SEEDS,'completed_pairs':0,'archive_write_operations_by_script':0}
 rows=[]; stability=[]
 env=os.environ.copy(); env.update(PYTHONDONTWRITEBYTECODE='1'); env.pop('PYTHONPATH',None)
 def run(args,name,seed=0,timeout=3600):
  e=env.copy(); e['PYTHONHASHSEED']=str(seed)
  with (out/(name+'_stdout.txt')).open('wb') as stdout,(out/(name+'_stderr.txt')).open('wb') as stderr:
   subprocess.run([sys.executable,'-B',*args],cwd=out,env=e,stdout=stdout,stderr=stderr,check=True,timeout=timeout)
 try:
  run(['-c',PROBE],'environment',timeout=120)
  versions=json.loads((out/'environment_stdout.txt').read_text(encoding='utf-8')); summary['versions']=versions
  if versions!=VERSIONS: raise RuntimeError('Environment differs from verified Step03B; review before execution')
  for name,(rel,expected) in FILES.items():
   p=archive/rel
   if sha(p)!=expected: raise RuntimeError('Archive SHA mismatch: '+rel)
   shutil.copyfile(p,out/name)
   if sha(out/name)!=expected: raise RuntimeError('Staged SHA mismatch: '+name)
  (out/'worker.py').write_text(WORKER,encoding='utf-8')
  contract={'scope':'Five fixed additional seeds, descriptive diagnostic only; seed 42 is previous reproduction, excluded from pilot; no signed method or tuning. Not the full 50-seed benchmark.', 'seeds':SEEDS,'versions':versions,'parameters':PARAMS,'inputs':{k:v[1] for k,v in FILES.items()},'worker_sha256':sha(out/'worker.py'),'pairing':'fresh process per method and seed, same graph order, Python/NumPy RNG seeds and PYTHONHASHSEED','improvement_rule':'delta Q > 1e-6 (original source improvement threshold); delta below -1e-10 flagged; report all pairs and partitions','runtime_scope':'algorithm call only; excludes graph loading and independent modularity check','timeout_per_run_seconds':3600,'failure_policy':'record failures, no replacement seeds; incomplete pilot requires review'}
  dump(out/'pilot_contract.json',contract)
  partitions={'acla':{},'louvain':{}}
  for seed in SEEDS:
   print(f'Seed {seed}: Louvain and original A-CLA',flush=True)
   row={'seed':seed,'status':'ERROR'}; results={}; errors=[]
   for mode in ('louvain','acla'):
    name=f'{mode}_seed{seed}'
    try:
     run(['worker.py',str(seed),mode,name+'.json',json.dumps(PARAMS)],name,seed)
     d=json.loads((out/(name+'.json')).read_text(encoding='utf-8'))
     if (d['nodes'],d['edges'])!=(4508,11531) or len(d['labels'])!=4508 or d['seed']!=seed or d['mode']!=mode: raise RuntimeError('Graph or run identity mismatch')
     if not math.isfinite(d['modularity']) or d['communities']!=len(set(d['labels'].values())): raise RuntimeError('Invalid result')
     results[mode]=d
     row.update({mode+'_Q':d['modularity'],mode+'_seconds':d['elapsed_seconds'],mode+'_communities':d['communities']})
    except Exception as e: errors.append(mode+': '+str(e))
   if len(results)==2:
    a,b=results['acla'],results['louvain']
    try:
     row.update(metrics(a['labels'],b['labels'])); delta=a['modularity']-b['modularity']; row['delta_Q']=delta
     row['status']='PASS' if delta>=-1e-10 else 'REVIEW_Q_LOSS'
     row['improved_Q']=delta>1e-6
     for mode,d in results.items(): partitions[mode][seed]=d['labels']
     print(f'  delta Q={delta:.9g}; same partition={row["exact_partition"]}',flush=True)
    except Exception as e: errors.append(str(e))
   row['error']='; '.join(errors); rows.append(row)
  for mode, ps in partitions.items():
   for i,s in enumerate(sorted(ps)):
    for t in sorted(ps)[i+1:]: stability.append(dict(method=mode,seed_a=s,seed_b=t,**metrics(ps[s],ps[t])))
  good=[r for r in rows if r['status']=='PASS']; summary.update(completed_pairs=len(good),improved_pairs=sum(r['improved_Q'] for r in good),identical_pairs=sum(r['exact_partition'] for r in good))
  if good:
   summary.update(median_delta_Q=statistics.median(r['delta_Q'] for r in good),max_delta_Q=max(r['delta_Q'] for r in good),median_acla_seconds=statistics.median(r['acla_seconds'] for r in good),median_louvain_seconds=statistics.median(r['louvain_seconds'] for r in good))
  summary['median_pairwise_ARI']={m:statistics.median([r['ARI'] for r in stability if r['method']==m]) for m in partitions if any(r['method']==m for r in stability)}
  summary['status']='PILOT_COMPLETE_REVIEW_REQUIRED' if len(good)==len(SEEDS) else 'PILOT_INCOMPLETE_REVIEW_REQUIRED'
 except Exception as e:
  summary['error']=str(e); (out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
 finally:
  for filename,data,fields in [('paired_results.csv',rows,['seed','status','louvain_Q','acla_Q','delta_Q','louvain_communities','acla_communities','louvain_seconds','acla_seconds','ARI','NMI','exact_partition','improved_Q','error']),('seed_stability.csv',stability,['method','seed_a','seed_b','ARI','NMI','exact_partition'])]:
   with (out/filename).open('w',newline='',encoding='utf-8') as f:
    w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(data)
  dump(out/'step03c_summary.json',summary)
  bundle=out/'Step03C_review_bundle.zip'
  with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
   for p in sorted(out.iterdir()):
    if p.is_file() and p.name not in ('adjacency.csv',bundle.name): z.write(p,p.name)
  print('\n=== PHASE II / STEP 03C ==='); print('Status:',summary['status']); print('Completed pairs:',summary['completed_pairs'],'/',len(SEEDS)); print('Improved Q:',summary.get('improved_pairs'),'| Identical:',summary.get('identical_pairs')); print('Median delta Q:',summary.get('median_delta_Q')); print('Median pairwise ARI:',summary.get('median_pairwise_ARI')); print('Upload:',bundle)
  if 'error' in summary: print('Error:',summary['error'])
 return 0 if summary['status']=='PILOT_COMPLETE_REVIEW_REQUIRED' else 1

if __name__=='__main__': raise SystemExit(main())
