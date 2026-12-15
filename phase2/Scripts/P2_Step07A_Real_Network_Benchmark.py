#!/usr/bin/env python3
"""Fixed-graph descriptive comparison; no signed extension, no Phase1 writes."""
import csv, hashlib, json, math, platform, statistics, time, traceback, zipfile
from collections import Counter
from datetime import datetime, timezone
from importlib import metadata
from itertools import combinations
from pathlib import Path

D9='GSE243219_NEW_PROJECT/08_NETWORK_CONSTRUCTION/D9_FINAL_MULTILAYER_NETWORK_CONSTRUCTION_20260906_001001/'
FILES={
 'nodes':(D9+'D9_MASTER_NODES.csv','c409355711550069d117cda86c80e9c8422fa6cc2608fba9821ef89369082f1e'),
 'edges':(D9+'D9_MRNA_MIRNA_ASSOCIATION_EDGES.csv','1b79f1b1a945ef8ee0c9b159e7e9504ec99cd33004153734aae0fc9a0d11f5fa'),
 'reference':('GSE243219_NEW_PROJECT/09_ACLA/D10J_ORIGINAL_ACLA_PROSPECTIVE_EXECUTION_20260906_223806/D10J_COMMUNITY_ASSIGNMENTS.csv','c2f92d75872181558c4940c8b7e2c2411a6e1fddb4609ba7d15534db911409bc')}
SEEDS=list(range(50))

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def dump(p,obj): p.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def write(p,rows,fields):
 with p.open('w',encoding='utf-8',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def version(name):
 try:return metadata.version(name)
 except metadata.PackageNotFoundError:return None

def agreement(a,b):
 if len(a)!=len(b) or not a: raise ValueError('Invalid aligned labels')
 n=len(a); A=Counter(a); B=Counter(b); C=Counter(zip(a,b)); c2=lambda x:x*(x-1)/2
 x=sum(map(c2,A.values()));y=sum(map(c2,B.values()));z=sum(map(c2,C.values()));total=c2(n)
 expected=x*y/total if total else 0;den=(x+y)/2-expected
 ari=(z-expected)/den if den else 1.0
 ha=-sum(v/n*math.log(v/n) for v in A.values());hb=-sum(v/n*math.log(v/n) for v in B.values())
 mi=sum(v/n*math.log(v*n/(A[i]*B[j])) for (i,j),v in C.items())
 return ari,2*mi/(ha+hb) if ha+hb else 1.0

def from_sets(groups,nodes):
 # Canonicalize independently of arbitrary labels. Reject overlaps/missing nodes.
 groups=sorted([sorted(g) for g in groups],key=lambda g:g[0]);result={}
 for j,g in enumerate(groups):
  for n in g:
   if n in result:raise ValueError('Duplicate partition node')
   result[n]=j
 if set(result)!=set(nodes):raise ValueError('Partition coverage mismatch')
 return result

def metrics(G,types,labels):
 # Standard and Barber bipartite modularity, both for the same binary graph.
 import networkx as nx
 m=G.number_of_edges(); groups={}; A=Counter();B=Counter();inside=Counter()
 for n,c in labels.items():
  groups.setdefault(c,set()).add(n)
  (A if types[n]=='mrna' else B)[c]+=G.degree(n)
 for u,v in G.edges:
  if labels[u]==labels[v]:inside[labels[u]]+=1
 q=nx.community.modularity(G,list(groups.values()),weight=None,resolution=1)
 qb=sum(inside[c]/m-A[c]*B[c]/(m*m) for c in groups)
 return dict(Q=q,Q_bipartite=qb,communities=len(groups),mixed_communities=sum(A[c]>0 and B[c]>0 for c in groups),largest_community=max(map(len,groups.values())),internal_edges=sum(inside.values()))

def main():
 root=Path(__file__).resolve().parent.parent; archive=root.parent/'phase1'
 if root.name.lower()!='phase2' or not archive.is_dir():raise SystemExit('Place in phase2/Scripts; phase1 must be sibling.')
 out=root/'Results'/'Step07A_Real_Network_Benchmark'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True)
 summary={'status':'BLOCKED_OR_ERROR','phase1_write_operations_by_script':0};records=[];labels_all={};pairs=[]
 try:
  import networkx as nx
  import community as pl
  versions={k:version(k) for k in ['networkx','python-louvain','numpy','scipy','igraph','leidenalg','infomap']}
  expected={'networkx':'3.4.2','python-louvain':'0.16','numpy':'1.26.4'}
  if platform.python_version()!='3.12.3' or any(versions[k]!=v for k,v in expected.items()):raise RuntimeError(f'Environment drift: {versions}')
  for role,(rel,h) in FILES.items():
   if sha(archive/rel)!=h:raise RuntimeError('Frozen SHA mismatch: '+role)
  contract={'purpose':'Descriptive fixed-network comparison; no method selected from Q alone','script_sha256':sha(Path(__file__)),'inputs':FILES,'python':platform.python_version(),'packages':versions,'seeds':SEEDS,'methods':{'python_louvain':'explicit random_state; resolution=1; binary weights','networkx_louvain':'seed; resolution=1; threshold=1e-7; binary weights','networkx_greedy':'deterministic; resolution=1; binary weights'},'reference':'Frozen original A-CLA seed42, not rerun; historical seed pilot remains separate','node_order':'lexicographic; edges canonical sorted; all components','metrics':['standard modularity','Barber bipartite modularity','ARI/NMI vs historical reference','pairwise seed stability','community counts','algorithm runtime'],'limitations':['No ground truth on biological graph; modularity is not biological accuracy','Seeds are not independent patients or graphs','Python-Louvain uses canonical node order and explicit random_state; not exact historical initializer replay','Leiden and Infomap dependency availability recorded, not executed; bipartite-specific optimizer deferred','Signed prototype not promoted after Step06B/C failures'],'failure_policy':'Record each method/seed failure, no replacement; do not silently omit','scope':'No signed fitting, no null generation, no external cohort analysis'}
  dump(out/'benchmark_contract.json',contract)
  types={r['node_id']:r['node_type'].strip().lower() for r in read(archive/FILES['nodes'][0])};nodes=sorted(types)
  if Counter(types.values())!=Counter({'mrna':4467,'mirna':41}):raise RuntimeError('Node type mismatch')
  es=read(archive/FILES['edges'][0]);edges=sorted(tuple(sorted((r['source'],r['target']))) for r in es)
  if len(edges)!=11531 or len(set(edges))!=len(edges) or any(u not in types or v not in types or types[u]==types[v] for u,v in edges):raise RuntimeError('Edge integrity mismatch')
  G=nx.Graph();G.add_nodes_from(nodes);G.add_edges_from(edges)
  if sorted(map(len,nx.connected_components(G)))!=[6,4502]:raise RuntimeError('Component mismatch')
  ref={r['node_id']:int(float(r['canonical_community_id'])) for r in read(archive/FILES['reference'][0])}
  if set(ref)!=set(nodes) or len(set(ref.values()))!=8 or abs(metrics(G,types,ref)['Q']-.5022686748930412)>1e-10:raise RuntimeError('Historical reference mismatch')
  base=[ref[n] for n in nodes];labels_all['historical_acla_42']=base
  records.append(dict(method='historical_acla',seed=42,status='REFERENCE',runtime_seconds='',**metrics(G,types,ref),ARI_vs_reference=1.0,NMI_vs_reference=1.0,error=''))
  methods={'python_louvain':lambda s:pl.best_partition(G,weight='weight',resolution=1,random_state=s),'networkx_louvain':lambda s:from_sets(nx.community.louvain_communities(G,weight=None,resolution=1,threshold=1e-7,seed=s),nodes),'networkx_greedy':lambda s:from_sets(nx.community.greedy_modularity_communities(G,weight=None,resolution=1),nodes)}
  for method,fn in methods.items():
   for seed in (SEEDS if method!='networkx_greedy' else [0]):
    rec=dict(method=method,seed=seed,status='FAIL',runtime_seconds='',Q='',Q_bipartite='',communities='',mixed_communities='',largest_community='',internal_edges='',ARI_vs_reference='',NMI_vs_reference='',error='')
    try:
     t=time.perf_counter();part=fn(seed);rec['runtime_seconds']=time.perf_counter()-t
     if set(part)!=set(nodes):raise ValueError('Partition node mismatch')
     a=[int(part[n]) for n in nodes];ari,nmi=agreement(a,base)
     rec.update(metrics(G,types,part),ARI_vs_reference=ari,NMI_vs_reference=nmi,status='PASS');labels_all[f'{method}_{seed}']=a
    except Exception as e:rec['error']=repr(e)
    records.append(rec)
    if seed%10==0:print(f'{method}: seed {seed} {rec["status"]}',flush=True)
  for method in methods:
   keys=[k for k in labels_all if k.startswith(method+'_')]
   for a,b in combinations(keys,2):
    ari,nmi=agreement(labels_all[a],labels_all[b]);pairs.append(dict(method=method,run_a=a,run_b=b,ARI=ari,NMI=nmi))
  aggregate={}
  for method in methods:
   rr=[r for r in records if r['method']==method and r['status']=='PASS'];pp=[p for p in pairs if p['method']==method]
   if rr:aggregate[method]={'completed':len(rr),'median_Q':statistics.median(r['Q'] for r in rr),'median_Q_bipartite':statistics.median(r['Q_bipartite'] for r in rr),'median_ARI_vs_reference':statistics.median(r['ARI_vs_reference'] for r in rr),'median_seed_pair_ARI':statistics.median(p['ARI'] for p in pp) if pp else None,'median_runtime_seconds':statistics.median(r['runtime_seconds'] for r in rr)}
  failed=sum(r['status']=='FAIL' for r in records)
  summary.update(status='BENCHMARK_COMPLETE_REVIEW_REQUIRED' if failed==0 and len(records)==102 else 'INCOMPLETE_REVIEW_REQUIRED',new_runs=len(records)-1,failed=failed,reference_Q=metrics(G,types,ref)['Q'],aggregate=aggregate,optional_packages={k:versions[k] for k in ['igraph','leidenalg','infomap']})
  write(out/'method_runs.csv',records,list(records[0]));write(out/'pairwise_stability.csv',pairs,['method','run_a','run_b','ARI','NMI'])
  dump(out/'aligned_partitions.json',{'nodes':nodes,'partitions':labels_all})
 except Exception as e:
  summary['error']=str(e);(out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
 finally:
  dump(out/'step07a_summary.json',summary);bundle=out/'Step07A_review_bundle.zip'
  with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
   for p in sorted(out.iterdir()):
    if p.is_file() and p!=bundle:z.write(p,p.name)
  print('\n=== PHASE II / STEP 07A ===');print('Status:',summary['status'])
  for m,v in summary.get('aggregate',{}).items():print(m,v)
  print('Optional packages:',summary.get('optional_packages'));print('Upload:',bundle)
  if 'error' in summary:print('Error:',summary['error'])
 return 0 if summary['status']=='BENCHMARK_COMPLETE_REVIEW_REQUIRED' else 1
if __name__=='__main__':raise SystemExit(main())
