#!/usr/bin/env python3
"""One fixed-seed replay of the immutable D10I wrapper, plus Louvain-only control.
No Phase1 writes. No dependency installations, parameter tuning or signed runs.
"""
from pathlib import Path
from datetime import datetime, timezone
import csv, hashlib, json, os, shutil, subprocess, sys, zipfile, math, traceback

H = 'GSE243219_NEW_PROJECT/09_ACLA/'
H10 = H+'D10H_R2_CORRECTED_ORIGINAL_ACLA_RECONCILIATION_TOPOLOGY_FREEZE_20260906_180940/'
I10 = H+'D10I_ORIGINAL_ACLA_PARAMETER_ENVIRONMENT_FREEZE_20260906_222323/'
J10 = H+'D10J_ORIGINAL_ACLA_PROSPECTIVE_EXECUTION_20260906_223806/'
FILES = {
 'source.py': (H10+'A-CLA.02.01.Modularity.PUBLICATION_PROVENANCE_COPY.py','ee3c3b735ba6593d5a6af155e599403e697f498b290dc75a39ff0e3ab90b07de'),
 'adjacency.csv': (H10+'D10H_ACLA_INPUT_ADJACENCY.csv','51dd8e6d5bfcec0dfef48be679878677e52d5a4de6eea3f7b2f6ef88a85558ee'),
 'wrapper.py': (I10+'D10I_FROZEN_EXECUTION_WRAPPER.py','794e5564de1cea41a172692cb95f70199563128c2e01beae8c4fd7ed4f58a5a5'),
 'historical_result.json': (J10+'D10J_ACLA_RESULT.json','4f5bdee777d40c2e3f54d3f1a7513073df51ad3867d4ad8ce659f79af4081612'),
}
HIST = {'python':'3.12.3','numpy':'2.5.2','pandas':'3.0.5','networkx':'3.0','python-louvain':'0.16'}
CURRENT = {'python':'3.12.3','numpy':'1.26.4','pandas':'2.2.2','networkx':'3.4.2','python-louvain':'0.16'}
PROBE = """import json,platform,importlib.metadata as m
import numpy,pandas,networkx,community
print(json.dumps(dict(python=platform.python_version(), **{p:m.version(p) for p in ['numpy','pandas','networkx','python-louvain']})))"""
INIT = '''import importlib.util,sys,random,json,time
from pathlib import Path
import numpy as np
import networkx as nx
random.seed(42); np.random.seed(42)
spec=importlib.util.spec_from_file_location('published_acla_exact',Path('source.py'))
m=importlib.util.module_from_spec(spec); sys.modules[spec.name]=m; spec.loader.exec_module(m)
assert m.HAS_LOUVAIN
G=m.make_graph(m.load_adjacency(Path('adjacency.csv')),True)
t=time.perf_counter(); labels=m.louvain_init(G); elapsed=time.perf_counter()-t
q=nx.algorithms.community.modularity(G,m.partition_to_communities(labels),weight=None)
Path('louvain_result.json').write_text(json.dumps({'nodes':len(G),'edges':G.number_of_edges(),'communities':len(set(labels.values())),'modularity':q,'elapsed_seconds':elapsed,'labels':{str(k):int(v) for k,v in labels.items()}},indent=2),encoding='utf-8')
'''

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()

def dump(p,x): p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')

def same_partition(a,b):
 if set(a)!=set(b): return False
 return len(set(zip(a.values(), (b[k] for k in a))))==len(set(a.values()))==len(set(b.values()))

def partition_metrics(a,b):
 from collections import Counter
 if set(a)!=set(b): raise ValueError('Different node sets')
 n=len(a); ca=Counter(a.values()); cb=Counter(b.values()); cab=Counter((a[k],b[k]) for k in a)
 c2=lambda x:x*(x-1)/2
 s=sum(map(c2,cab.values())); sa=sum(map(c2,ca.values())); sb=sum(map(c2,cb.values())); total=c2(n)
 expected=sa*sb/total if total else 0; den=(sa+sb)/2-expected
 ari=(s-expected)/den if den else 1.0
 ha=-sum(v/n*math.log(v/n) for v in ca.values()); hb=-sum(v/n*math.log(v/n) for v in cb.values())
 mi=sum(v/n*math.log(v*n/(ca[i]*cb[j])) for (i,j),v in cab.items()); nmi=2*mi/(ha+hb) if ha+hb else 1.0
 return {'ARI':ari,'NMI':nmi,'exact_partition':same_partition(a,b)}

def main():
 root=Path(__file__).resolve().parent.parent
 archive=root.parent/'phase1'
 if not archive.is_dir(): raise SystemExit('Phase1 archive missing')
 out=root/'Results'/'Step03B_ACLA_Reproduction'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out.mkdir(parents=True)
 env=os.environ.copy(); env.update(PYTHONHASHSEED='42',PYTHONDONTWRITEBYTECODE='1'); env.pop('PYTHONPATH',None)
 summary={'step':'P2-Step03B','status':'BLOCKED_OR_ERROR','historical_environment':HIST,'seed':42,'runs_authorized':1,'acla_runs_started':0,'archive_write_operations_by_script':0}
 def run(args,name):
  print('Running '+name+' ...',flush=True)
  with (out/(name+'_stdout.txt')).open('wb') as stdout,(out/(name+'_stderr.txt')).open('wb') as stderr:
   subprocess.run([sys.executable,'-B',*args],cwd=out,env=env,stdout=stdout,stderr=stderr,check=True)
 try:
  run(['-c',PROBE],'environment')
  versions=json.loads((out/'environment_stdout.txt').read_text(encoding='utf-8')); summary['observed_environment']=versions
  if versions==HIST: mode='HISTORICAL_VERSION_MATCH'
  elif versions==CURRENT: mode='CURRENT_ENVIRONMENT_COMPATIBILITY_REPLAY'
  else: raise RuntimeError('Unreviewed environment drift; no algorithm run authorized')
  summary['mode']=mode
  for name,(rel,expected) in FILES.items():
   p=archive/rel
   if sha(p)!=expected: raise RuntimeError('SHA mismatch: '+rel)
   shutil.copyfile(p,out/name)
   if sha(out/name)!=expected: raise RuntimeError('Staged copy SHA mismatch: '+name)
  historical=json.loads((out/'historical_result.json').read_text(encoding='utf-8-sig'))
  if len(historical['labels'])!=4508 or historical['communities']!=8 or abs(historical['modularity']-0.5022686748930412)>1e-12: raise RuntimeError('Historical reference does not match frozen summary')
  contract={'mode':mode,'versions':versions,'expected_sha256':{k:v[1] for k,v in FILES.items()},'seed':42,'pythonhashseed':42,'numpy_seed':42,'parameters':{'iterations':200,'alpha0':0.20,'alpha_min':0.01,'global_weight':0.35,'patience':10,'binarize':True,'modularity_weight':None},'replay_acceptance':{'same_node_set':True,'same_partition_up_to_label_permutation':True,'modularity_absolute_tolerance':1e-10},'louvain_control':'same source initializer, same node order and RNG setup, one separate fresh process','scope':'one original replay and one initializer only; no signed optimization; no tuning'}
  dump(out/'replay_contract.json',contract)
  summary['acla_runs_started']=1
  run(['wrapper.py','source.py','adjacency.csv','replay_result.json'],'acla')
  run(['-c',INIT],'louvain')
  replay=json.loads((out/'replay_result.json').read_text()); init=json.loads((out/'louvain_result.json').read_text())
  a,b,c=historical['labels'],replay['labels'],init['labels']
  if (init['nodes'],init['edges'])!=(4508,11531) or set(a)!=set(b) or set(a)!=set(c): raise RuntimeError('Graph or node set mismatch')
  for x in (historical,replay,init):
   if x['communities']!=len(set(x['labels'].values())) or not math.isfinite(x['modularity']): raise RuntimeError('Invalid partition result')
  metrics=partition_metrics(a,b); diff=abs(replay['modularity']-historical['modularity'])
  matched=metrics['exact_partition'] and diff<=1e-10
  summary.update(historical_modularity=historical['modularity'],replay_modularity=replay['modularity'],replay_communities=replay['communities'],modularity_abs_diff=diff,**metrics,louvain_modularity=init['modularity'],louvain_communities=init['communities'],acla_minus_louvain_Q=replay['modularity']-init['modularity'],replay_vs_louvain=partition_metrics(b,c),replay_elapsed_seconds=replay['elapsed_seconds'])
  summary['status']='REPLAY_MATCH_REVIEW_REQUIRED' if matched else 'REPLAY_DIFFERENCE_REVIEW_REQUIRED'
  summary['exact_historical_environment_reproduced']=False # version agreement alone does not establish full environment identity
 except Exception as e:
  summary['error']=str(e); (out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
 finally:
  dump(out/'step03b_summary.json',summary)
  bundle=out/'Step03B_review_bundle.zip'
  with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
   for p in sorted(out.iterdir()):
    if p.is_file() and p.name not in ('adjacency.csv',bundle.name): z.write(p,p.name)
  print('\n=== PHASE II / STEP 03B ===')
  print('Status:',summary['status']); print('Mode:',summary.get('mode','NOT_RUN'))
  if 'ARI' in summary:
   print('Historical Q:',summary['historical_modularity'],'| Replay Q:',summary['replay_modularity'])
   print('ARI:',summary['ARI'],'| NMI:',summary['NMI'],'| Exact partition:',summary['exact_partition'])
   print('Louvain Q:',summary['louvain_modularity'],'| A-CLA minus Louvain Q:',summary['acla_minus_louvain_Q'])
  if 'error' in summary: print('Error:',summary['error'])
  print('Upload:',bundle)
 return 0 if summary['status']!='BLOCKED_OR_ERROR' else 1

if __name__=='__main__': raise SystemExit(main())
