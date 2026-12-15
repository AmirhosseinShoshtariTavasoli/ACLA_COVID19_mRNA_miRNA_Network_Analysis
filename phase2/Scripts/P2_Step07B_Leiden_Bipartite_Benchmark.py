#!/usr/bin/env python3
"""Frozen graph benchmark continuation. Leiden and matched Barber local refinement.
No Phase1 writes. No selection of primary biological method on modularity alone.
"""
import csv, hashlib, importlib.util, json, platform, random, statistics, sys, time, traceback, zipfile
from collections import Counter
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

PREVIOUS_SCRIPT='P2_Step07A_Real_Network_Benchmark.py'
PREVIOUS_SHA='2a992d3fa5ebc57ab94e56b2c369f98cc584f4658bf3be52e9964adf1f5f520a'
PREVIOUS_RUN='20261214T175929_000386Z'
PREVIOUS_FILES={
 'aligned_partitions.json':'585fdd8706436a1b941fd9d875ad79f955a6c9ac795b2efa71fdb8a648fbbb37',
 'method_runs.csv':'3d22a827f71f3b80ac4d1908718a77a2365c55afd2c2935af436e4591aecd4dd',
 'benchmark_contract.json':'489b384f5e9188198b085e069ac3ed1c7260a2b0cceb88af550522cd7328906f'}
SEEDS=range(50)
MAX_SWEEPS=100


def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()


def barber_refine(neighbors, sides, initial, seed):
 """Monotone, seeded single-node ascent of Barber Q, gamma=1, binary edges.
 Candidates: neighbor labels and a new singleton. Not a multilevel optimizer.
 Gain numerator is an exact integer (denominator m*m), avoiding float ties.
 """
 n=len(initial);m=sum(map(len,neighbors))//2
 if m<=0:raise ValueError('No edges')
 labels=list(initial);deg=list(map(len,neighbors)); totals=[Counter(),Counter()]
 for i,c in enumerate(labels):totals[sides[i]][c]+=deg[i]
 next_label=max(labels)+1; rng=random.Random(seed);order=list(range(n)); trace=[]
 total_gain=0;converged=False
 for sweep in range(1,MAX_SWEEPS+1):
  rng.shuffle(order);moves=0;gain_sum=0
  for i in order:
   old=labels[i];opp=totals[1-sides[i]]; links=Counter(labels[j] for j in neighbors[i]);k=deg[i]
   # Compare the exact change in m^2*Qb. Only strictly positive moves.
   # Any non-neighbor existing community cannot beat a new singleton.
   best=old;best_gain=0
   for c in sorted(links.keys() | {next_label}):
    if c==old:continue
    gain=m*(links[c]-links[old])-k*(opp[c]-opp[old])
    if gain>best_gain:best_gain=gain;best=c
   if best==old:continue
   if best==next_label:next_label+=1
   totals[sides[i]][old]-=k;totals[sides[i]][best]+=k
   labels[i]=best;moves+=1;gain_sum+=best_gain
  total_gain+=gain_sum
  trace.append({'sweep':sweep,'accepted_moves':moves,'delta_Q_bipartite':gain_sum/(m*m),'cumulative_delta_Q_bipartite':total_gain/(m*m)})
  if moves==0:converged=True;break
 return labels,trace,converged,total_gain/(m*m)


def main():
 root=Path(__file__).resolve().parent.parent;archive=root.parent/'phase1'
 if root.name.lower()!='phase2' or not archive.is_dir():raise SystemExit('Place in phase2/Scripts; phase1 must be sibling.')
 out=root/'Results'/'Step07B_Leiden_Bipartite_Benchmark'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True)
 summary={'status':'BLOCKED_OR_ERROR','phase1_write_operations_by_script':0};records=[];parts={};pairs=[];traces=[]
 def dump(p,obj):p.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
 try:
  # Reuse the audited graph loading/metric functions, not its execution.
  previous=root/'Scripts'/PREVIOUS_SCRIPT
  if sha(previous)!=PREVIOUS_SHA:raise RuntimeError('Step07A script hash mismatch')
  sys.dont_write_bytecode=True
  spec=importlib.util.spec_from_file_location('step07a_frozen',previous);a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
  import networkx as nx
  import igraph as ig
  import leidenalg as la
  versions={k:a.version(k) for k in ['networkx','python-louvain','numpy','scipy','igraph','leidenalg','infomap']}
  expected={'networkx':'3.4.2','python-louvain':'0.16','numpy':'1.26.4','scipy':'1.13.0','igraph':'0.11.5','leidenalg':'0.10.2'}
  if platform.python_version()!='3.12.3' or any(versions[k]!=v for k,v in expected.items()):raise RuntimeError(f'Environment drift: {versions}')
  for role,(rel,h) in a.FILES.items():
   if sha(archive/rel)!=h:raise RuntimeError('Frozen Phase1 SHA mismatch: '+role)
  prior=root/'Results'/'Step07A_Real_Network_Benchmark'/PREVIOUS_RUN
  for name,h in PREVIOUS_FILES.items():
   if sha(prior/name)!=h:raise RuntimeError('Step07A output hash mismatch: '+name)
  saved=json.loads((prior/'aligned_partitions.json').read_text(encoding='utf-8'))
  old_runs={(r['method'],int(r['seed'])):r for r in a.read(prior/'method_runs.csv')}
  types={r['node_id']:r['node_type'].strip().lower() for r in a.read(archive/a.FILES['nodes'][0])};nodes=sorted(types)
  if Counter(types.values())!=Counter({'mrna':4467,'mirna':41}) or saved['nodes']!=nodes:raise RuntimeError('Node alignment mismatch')
  es=sorted(tuple(sorted((r['source'],r['target']))) for r in a.read(archive/a.FILES['edges'][0]))
  if len(es)!=11531 or len(set(es))!=len(es) or any(u not in types or v not in types or types[u]==types[v] for u,v in es):raise RuntimeError('Edge integrity mismatch')
  G=nx.Graph();G.add_nodes_from(nodes);G.add_edges_from(es)
  if sorted(map(len,nx.connected_components(G)))!=[6,4502]:raise RuntimeError('Component mismatch')
  ref={r['node_id']:int(float(r['canonical_community_id'])) for r in a.read(archive/a.FILES['reference'][0])}
  ref_labels=[ref[n] for n in nodes];reference=a.metrics(G,types,ref)
  if ref_labels!=saved['partitions']['historical_acla_42'] or abs(reference['Q']-.5022686748930412)>1e-10:raise RuntimeError('Reference mismatch')
  idx={n:i for i,n in enumerate(nodes)};edges=[(idx[u],idx[v]) for u,v in es]
  neighbors=[[] for _ in nodes];sides=[0 if types[n]=='mrna' else 1 for n in nodes]
  for u,v in edges:neighbors[u].append(v);neighbors[v].append(u)
  # Binary, undirected graph identical to Step07A.
  igraph=ig.Graph(n=len(nodes),edges=edges,directed=False)
  contract={'purpose':'Descriptive comparison of Leiden and matched bipartite refinement', 'script_sha256':sha(Path(__file__)), 'previous_script_sha256':PREVIOUS_SHA,'previous_run':PREVIOUS_RUN,'previous_outputs_sha256':PREVIOUS_FILES,'phase1_inputs':a.FILES,'python':platform.python_version(),'packages':versions,'seeds':list(SEEDS),'methods':{'leiden_modularity':'ModularityVertexPartition; singleton default; n_iterations=-1; unweighted; explicit seed','barber_refinement':'Start from corresponding saved Python-Louvain partition; exact positive single-node gain; neighbor communities or new singleton; gamma=1; max 100 sweeps'},'metrics':['Q','Barber Q','ARI/NMI vs reference','seed stability','initial-to-final change for Barber','runtime','disconnected community count'],'limitations':['Barber refinement is a local optimizer, not a full bipartite multilevel method or global optimum','Barber runtime excludes previous Louvain initialization','Leiden optimizes ordinary Q; Barber optimizes Q_bipartite; not equivalent objectives','No known biological ground truth; repeated seeds are not independent datasets','Infomap not run in this step; dependency missing in Step07A','No signed method or adaptive learning superiority claim'],'failure_policy':'Record failures without replacing seeds; cap hits explicitly reported; no Phase1 writes.'}
  dump(out/'benchmark_contract.json',contract)
  fields=['method','seed','status','runtime_seconds','Q','Q_bipartite','communities','mixed_communities','largest_community','internal_edges','ARI_vs_reference','NMI_vs_reference','disconnected_communities','initial_Q','initial_Q_bipartite','delta_Q','delta_Q_bipartite','ARI_vs_initializer','accepted_moves','sweeps','converged','error']
  for method in ['leiden_modularity','barber_refinement']:
   for seed in SEEDS:
    rec=dict.fromkeys(fields,'');rec.update(method=method,seed=seed,status='FAIL')
    try:
     if method=='leiden_modularity':
      t=time.perf_counter();p=la.find_partition(igraph,la.ModularityVertexPartition,n_iterations=-1,seed=seed);labels=list(map(int,p.membership));rec['runtime_seconds']=time.perf_counter()-t
     else:
      init=list(map(int,saved['partitions'][f'python_louvain_{seed}']));initial_metrics=a.metrics(G,types,dict(zip(nodes,init)))
      if any(abs(initial_metrics[k]-float(old_runs['python_louvain',seed][k]))>1e-10 for k in ['Q','Q_bipartite']):raise RuntimeError('Initializer metrics mismatch')
      t=time.perf_counter();labels,trace,converged,gain=barber_refine(neighbors,sides,init,seed);rec['runtime_seconds']=time.perf_counter()-t
      rec.update(initial_Q=initial_metrics['Q'],initial_Q_bipartite=initial_metrics['Q_bipartite'],ARI_vs_initializer=a.agreement(init,labels)[0],accepted_moves=sum(x['accepted_moves'] for x in trace),sweeps=len(trace),converged=converged)
      traces.extend(dict(seed=seed,**x) for x in trace)
     if len(labels)!=len(nodes):raise ValueError('Partition length mismatch')
     part=dict(zip(nodes,labels));result=a.metrics(G,types,part);ari,nmi=a.agreement(labels,ref_labels)
     groups={}
     for n,c in part.items():groups.setdefault(c,[]).append(n)
     rec.update(result,ARI_vs_reference=ari,NMI_vs_reference=nmi,disconnected_communities=sum(not nx.is_connected(G.subgraph(g)) for g in groups.values()))
     if method=='barber_refinement':
      rec.update(delta_Q=result['Q']-initial_metrics['Q'],delta_Q_bipartite=result['Q_bipartite']-initial_metrics['Q_bipartite'])
      if abs(rec['delta_Q_bipartite']-gain)>1e-10 or rec['delta_Q_bipartite'] < -1e-10:raise RuntimeError('Exact Barber gain reconciliation failed')
     rec['status']='PASS';parts[f'{method}_{seed}']=labels
    except Exception as e:rec['error']=repr(e)
    records.append(rec)
    if seed%10==0:print(f'{method}: seed {seed} {rec["status"]}',flush=True)
  for method in ['leiden_modularity','barber_refinement']:
   for k1,k2 in combinations([k for k in parts if k.startswith(method+'_')],2):
    ari,nmi=a.agreement(parts[k1],parts[k2]);pairs.append(dict(method=method,run_a=k1,run_b=k2,ARI=ari,NMI=nmi))
  aggregate={}
  for method in ['leiden_modularity','barber_refinement']:
   rr=[r for r in records if r['method']==method and r['status']=='PASS'];pp=[r for r in pairs if r['method']==method]
   if not rr:continue
   med=lambda k:statistics.median(r[k] for r in rr)
   aggregate[method]={'completed':len(rr),'median_Q':med('Q'),'median_Q_bipartite':med('Q_bipartite'),'median_ARI_vs_reference':med('ARI_vs_reference'),'median_seed_pair_ARI':statistics.median(r['ARI'] for r in pp) if pp else None,'median_runtime_seconds':med('runtime_seconds'),'median_communities':med('communities'),'runs_with_disconnected_communities':sum(r['disconnected_communities']>0 for r in rr)}
   if method=='barber_refinement':aggregate[method].update(median_delta_Q_bipartite=med('delta_Q_bipartite'),median_delta_Q=med('delta_Q'),improved=sum(r['delta_Q_bipartite']>1e-10 for r in rr),converged=sum(r['converged'] for r in rr),median_ARI_vs_initializer=med('ARI_vs_initializer'))
  failures=sum(r['status']!='PASS' for r in records);caps=sum(r['method']=='barber_refinement' and r['status']=='PASS' and not r['converged'] for r in records)
  summary.update(status='BENCHMARK_COMPLETE_REVIEW_REQUIRED' if not failures and len(records)==100 and not caps else 'INCOMPLETE_OR_CAP_REVIEW_REQUIRED',new_runs=len(records),failed=failures,barber_cap_hits=caps,reference=reference,aggregate=aggregate,infomap_available=versions['infomap'] is not None)
  a.write(out/'method_runs.csv',records,fields);a.write(out/'pairwise_stability.csv',pairs,['method','run_a','run_b','ARI','NMI']);a.write(out/'barber_sweep_trace.csv',traces,['seed','sweep','accepted_moves','delta_Q_bipartite','cumulative_delta_Q_bipartite']);dump(out/'aligned_partitions.json',{'nodes':nodes,'partitions':parts})
 except Exception as e:
  summary['error']=str(e);(out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
 finally:
  dump(out/'step07b_summary.json',summary);bundle=out/'Step07B_review_bundle.zip'
  with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
   for p in sorted(out.iterdir()):
    if p.is_file() and p!=bundle:z.write(p,p.name)
  print('\n=== PHASE II / STEP 07B ===');print('Status:',summary['status'])
  for method,v in summary.get('aggregate',{}).items():print(method,v)
  print('Barber cap hits:',summary.get('barber_cap_hits'));print('Upload:',bundle)
  if 'error' in summary:print('Error:',summary['error'])
 return 0 if summary['status']=='BENCHMARK_COMPLETE_REVIEW_REQUIRED' else 1

if __name__=='__main__':raise SystemExit(main())
