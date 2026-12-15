#!/usr/bin/env python3
"""Matched optimized topology null test. Phase1 is read-only.
Parallel reversible switch-chain design; pilot-informed chain length.
"""
import csv, hashlib, importlib.util, json, math, platform, random, statistics, sys, traceback, zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

N_NULL=199
PROPOSALS_PER_EDGE=50
HUB_SEED=84000
NULL_SEEDS=tuple(range(84100,84100+N_NULL))
OPT_SEEDS=(0,1,2,3,4)
ALPHA=.05
A='P2_Step07A_Real_Network_Benchmark.py'
B='P2_Step07B_Leiden_Bipartite_Benchmark.py'
P='P2_Step08A_Bipartite_Null_Mixing_Pilot.py'
SCRIPT_HASHES={A:'2a992d3fa5ebc57ab94e56b2c369f98cc584f4658bf3be52e9964adf1f5f520a',B:'4490bc177733d702e0d191b6d6c9021ea7d7061fa0fae20c43666290cc3f672c',P:'7b4e16e93193d9a7cbfb30039633b4efe1194a500e61b798e58082599f0ccf39'}
PILOT_RUN='20261214T190508_077188Z'
PILOT_HASHES={'mixing_checkpoints.csv':'07d8e397aa44d02d9aec90e37d4445dd9303358862d4b5be781d97cd35ecaed1','mixing_summary.csv':'f168f2685e3fce2f5d6cd51b3c643570672475f867de59c0c87fa95e89110c0e','pilot_contract.json':'7ff64e38ef46bdd9b33514ab51b86bd73cf9b75f75cebe12fffd968dcb5f0e58','step08a_summary.json':'7a89d52bda1344c6e4a0fa61288f2e6dd362bff5bc980e4a97126f21a945399a'}

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for x in iter(lambda:f.read(1024*1024),b''):h.update(x)
 return h.hexdigest()

def load(p):
 spec=importlib.util.spec_from_file_location(p.stem,p);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def holm(ps):
 keys=sorted(ps,key=ps.get);out={};prev=0.
 for i,k in enumerate(keys):
  prev=max(prev,min(1.,(len(keys)-i)*ps[k]));out[k]=prev
 return out

def upper_rank(observed,values):
 if not values or not all(math.isfinite(x) for x in [observed,*values]):raise ValueError('Missing/nonfinite statistics')
 # Treat numerical ties conservatively.
 k=sum(x>=observed-1e-12 for x in values)
 return k,(1+k)/(1+len(values))

def edge_hash(es):
 return hashlib.sha256(json.dumps(sorted(es),separators=(',',':'),ensure_ascii=False).encode()).hexdigest()

def optimize(edges,nodes,types,ld,rd,a,b,p,ref,seeds,graph_id):
 import networkx as nx
 import community as pl
 import igraph as ig
 import leidenalg as la
 # Canonical ordering for every graph, including the observed graph.
 es=sorted(tuple(sorted(e)) for e in edges);idx={n:i for i,n in enumerate(nodes)}
 G=nx.Graph();G.add_nodes_from(nodes);G.add_edges_from(es)
 indexed=[(idx[u],idx[v]) for u,v in es];igG=ig.Graph(n=len(nodes),edges=indexed,directed=False)
 neighbors=[[] for n in nodes];sides=[0 if types[n]=='mrna' else 1 for n in nodes]
 for u,v in indexed:neighbors[u].append(v);neighbors[v].append(u)
 rows=[]
 for seed in seeds:
  labels=list(map(int,la.find_partition(igG,la.ModularityVertexPartition,n_iterations=-1,seed=seed).membership))
  l=dict(zip(nodes,labels));q,qb,inside=p.fixed_metrics(edges,l,ld,rd)
  if abs(a.metrics(G,types,l)['Q']-q)>1e-10:raise RuntimeError('Leiden Q mismatch')
  rows.append(dict(graph_id=graph_id,method='leiden',seed=seed,Q=q,Q_bipartite=qb,communities=len(set(labels)),converged=True))
  initial=pl.best_partition(G,weight='weight',resolution=1,random_state=seed)
  iq,iqb,_=p.fixed_metrics(edges,initial,ld,rd)
  labels,trace,converged,gain=b.barber_refine(neighbors,sides,[initial[n] for n in nodes],seed)
  l=dict(zip(nodes,labels));q,qb,inside=p.fixed_metrics(edges,l,ld,rd)
  if not converged:raise RuntimeError(f'Barber sweep cap: {graph_id}/{seed}')
  if abs(qb-iqb-gain)>1e-10 or qb<iqb-1e-10:raise RuntimeError('Barber gain mismatch')
  rows.append(dict(graph_id=graph_id,method='barber',seed=seed,Q=q,Q_bipartite=qb,communities=len(set(labels)),converged=converged))
 fq,fqb,_=p.fixed_metrics(edges,ref,ld,rd)
 stats={'leiden_max_Q':max(r['Q'] for r in rows if r['method']=='leiden'),'barber_max_Qb':max(r['Q_bipartite'] for r in rows if r['method']=='barber'),'fixed_acla_Q_descriptive':fq,'fixed_acla_Qb_descriptive':fqb,'components':nx.number_connected_components(G)}
 return rows,stats

def main():
 root=Path(__file__).resolve().parent.parent;archive=root.parent/'phase1'
 if root.name.lower()!='phase2' or not archive.is_dir():raise SystemExit('Place in phase2/Scripts; phase1 must be sibling.')
 out=root/'Results'/'Step08B_Optimized_Bipartite_Null_Test'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True)
 summary={'status':'BLOCKED_OR_ERROR','phase1_write_operations_by_script':0};runs=[];graphs=[]
 def dump(name,o):(out/name).write_text(json.dumps(o,indent=2,allow_nan=False),encoding='utf-8')
 try:
  sys.dont_write_bytecode=True
  for name,h in SCRIPT_HASHES.items():
   if sha(root/'Scripts'/name)!=h:raise RuntimeError('Historical script hash mismatch: '+name)
  a,b,p=(load(root/'Scripts'/x) for x in (A,B,P))
  expected={'networkx':'3.4.2','python-louvain':'0.16','numpy':'1.26.4','scipy':'1.13.0','igraph':'0.11.5','leidenalg':'0.10.2'}
  versions={k:a.version(k) for k in expected}
  if platform.python_version()!='3.12.3' or versions!=expected:raise RuntimeError(f'Environment drift: {versions}')
  pilot=root/'Results'/'Step08A_Bipartite_Null_Mixing_Pilot'/PILOT_RUN
  for name,h in PILOT_HASHES.items():
   if sha(pilot/name)!=h:raise RuntimeError('Step08A output hash mismatch: '+name)
  for role,(rel,h) in a.FILES.items():
   if sha(archive/rel)!=h:raise RuntimeError('Phase1 input hash mismatch: '+role)
  raw=a.read(archive/a.FILES['nodes'][0]);types={r['node_id']:r['node_type'].strip().lower() for r in raw};nodes=sorted(types)
  if len(raw)!=len(types) or Counter(types.values())!=Counter({'mrna':4467,'mirna':41}):raise RuntimeError('Node mismatch')
  orig=[]
  for r in a.read(archive/a.FILES['edges'][0]):
   u,v=r['source'],r['target']
   if u not in types or v not in types or types[u]==types[v]:raise RuntimeError('Non-bipartite edge')
   orig.append((u,v) if types[u]=='mrna' else (v,u))
  orig.sort();oset=set(orig);m=len(orig);ld=Counter(u for u,v in orig);rd=Counter(v for u,v in orig)
  if m!=11531 or len(ld)!=4467 or len(rd)!=41:raise RuntimeError('Graph size mismatch')
  p.verify(orig,oset,ld,rd)
  ref={r['node_id']:int(float(r['canonical_community_id'])) for r in a.read(archive/a.FILES['reference'][0])}
  if set(ref)!=set(nodes) or abs(p.fixed_metrics(orig,ref,ld,rd)[0]-.5022686748930412)>1e-10:raise RuntimeError('Reference mismatch')
  contract={'script_sha256':sha(Path(__file__)),'dependencies':SCRIPT_HASHES,'pilot_outputs':PILOT_HASHES,'phase1_inputs':a.FILES,'environment':versions,'null_count':N_NULL,'proposals_per_edge':PROPOSALS_PER_EDGE,'hub_seed':HUB_SEED,'branch_seeds':NULL_SEEDS,'optimizer_seeds':OPT_SEEDS,'primary_statistics':['leiden_max_Q','barber_max_Qb'],'multiple_testing':'Holm for two upper-tail tests, alpha 0.05; ties counted against rejection','null':'Uniform simple bipartite graph conditional on labeled node degrees; reversible edge-switch proposals with rejection self-loops. Generate a hub from observed graph, then independent branches from that hub with the same fixed number of proposals. Under a fixed reversible kernel and stationary null, the observed endpoint and branch endpoints are exchangeable conditional on hub; branch graphs are not marginally independent.','selection':'Max over the same five fixed seeds for each graph; rerun both optimizers and Louvain initialization on every graph. Historical A-CLA fixed scores descriptive only.','limitations':['Chain length chosen using observed-graph pilot, so rank inference is treated as pilot-informed rather than strictly preregistered exact inference.','No claim that 50 proposals/edge proves full mixing.','Tests graph topology conditional on degree, not patient-level association significance or biological function.','No sign preservation; no signed inference.','Fixed five seed budget differs from descriptive 50-seed benchmark.','A-CLA is not rerun and is not included in inferential method comparisons.'],'failure_policy':'No replacement seeds or dropping failures; incomplete or cap-hit runs suppress inference.'}
  dump('null_test_contract.json',contract)
  rr,obs=optimize(orig,nodes,types,ld,rd,a,b,p,ref,OPT_SEEDS,'observed');runs.extend(rr)
  if obs['components']!=2:raise RuntimeError('Observed component mismatch')
  graphs.append(dict(graph_id='observed',branch_seed='',degree_integrity='PASS',acceptance_rate='',overlap_observed=1.,edge_sha256=edge_hash(orig),**obs))
  hub=list(orig);hs=set(orig);n_attempts=PROPOSALS_PER_EDGE*m
  ha=p.advance(hub,hs,random.Random(HUB_SEED),n_attempts);p.verify(hub,hs,ld,rd)
  # Canonicalize at the hub. Edge-position pair selection is uniform regardless of ordering.
  hub.sort();dump('hub_qc.json',{'seed':HUB_SEED,'attempts':n_attempts,'accepted':ha,'degree_integrity':'PASS','edge_sha256':edge_hash(hub),'overlap_observed':len(hs&oset)/m})
  for i,seed in enumerate(NULL_SEEDS,1):
   ed=list(hub);es=set(hs);acc=p.advance(ed,es,random.Random(seed),n_attempts);p.verify(ed,es,ld,rd)
   gid=f'null_{i:03d}';rr,st=optimize(ed,nodes,types,ld,rd,a,b,p,ref,OPT_SEEDS,gid);runs.extend(rr)
   graphs.append(dict(graph_id=gid,branch_seed=seed,degree_integrity='PASS',acceptance_rate=acc/n_attempts,overlap_observed=len(es&oset)/m,edge_sha256=edge_hash(ed),**st))
   if i%10==0 or i==N_NULL:print(f'Null {i}/{N_NULL}: degree QC PASS',flush=True)
  if len(graphs)!=N_NULL+1 or len(runs)!=2*len(OPT_SEEDS)*(N_NULL+1):raise RuntimeError('Incomplete evaluation')
  results={}
  for k in ['leiden_max_Q','barber_max_Qb']:
   vals=[r[k] for r in graphs[1:]];ex,pval=upper_rank(obs[k],vals)
   results[k]={'observed':obs[k],'null_median':statistics.median(vals),'null_min':min(vals),'null_max':max(vals),'delta_vs_null_median':obs[k]-statistics.median(vals),'exceedances':ex,'rank_p':pval}
  adj=holm({k:r['rank_p'] for k,r in results.items()})
  for k,r in results.items():r.update(holm_p=adj[k],reject_at_0_05=adj[k]<=ALPHA)
  summary.update(status='OPTIMIZED_NULL_TEST_COMPLETE_REVIEW_REQUIRED',null_graphs=N_NULL,optimizer_evaluations=len(runs),degree_checks=N_NULL+1,unique_branch_graph_hashes=len({r['edge_sha256'] for r in graphs[1:]}),results=results,scope='Pilot-informed topology null; no biological or patient-level inference')
 except Exception as e:
  summary['error']=str(e);(out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
 finally:
  for name,rows in [('method_runs.csv',runs),('graph_statistics.csv',graphs)]:
   if rows:
    with (out/name).open('w',encoding='utf-8',newline='') as f:
     w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
  dump('step08b_summary.json',summary);bundle=out/'Step08B_review_bundle.zip'
  with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
   for f in sorted(out.iterdir()):
    if f.is_file() and f!=bundle:z.write(f,f.name)
  print('\n=== PHASE II / STEP 08B ===');print('Status:',summary['status']);print('Null graphs:',summary.get('null_graphs',len(graphs)-1 if graphs else 0),'| Optimizer evaluations:',len(runs))
  for k,r in summary.get('results',{}).items():print(k,r)
  if 'error' in summary:print('Error:',summary['error'])
  print('Upload:',bundle)
 return 0 if summary['status']=='OPTIMIZED_NULL_TEST_COMPLETE_REVIEW_REQUIRED' else 1

if __name__=='__main__':raise SystemExit(main())
