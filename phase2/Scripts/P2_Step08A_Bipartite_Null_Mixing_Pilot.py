#!/usr/bin/env python3
"""Development pilot for simple degree-preserving bipartite null graphs.
No inferential p-values, no Phase1 writes. Fixed attempt counts (including rejects).
"""
import csv, hashlib, importlib.util, json, math, platform, random, statistics, sys, traceback, zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SEEDS=list(range(83000,83008))
CHECKPOINTS=[1,5,10,20,50]
A_SCRIPT='P2_Step07A_Real_Network_Benchmark.py'
A_SHA='2a992d3fa5ebc57ab94e56b2c369f98cc584f4658bf3be52e9964adf1f5f520a'
B_SCRIPT='P2_Step07B_Leiden_Bipartite_Benchmark.py'
B_SHA='4490bc177733d702e0d191b6d6c9021ea7d7061fa0fae20c43666290cc3f672c'
B_RUN='20261214T185925_239035Z'
B_FILES={'aligned_partitions.json':'31f0032748fe0b9f7e966f76ba758e38a114af65fc1f7ee34fb2fbd1138db437','benchmark_contract.json':'0ebd819aaa78e443da0e62fa359938f94fdc08ab29fc62ebc25f30a71577b4b7','method_runs.csv':'7ba461dcd2fc87bd4343eb97ad0d9ee001b6584befc15c7891dd20230ebe3697'}

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()

def advance(edges, edge_set, rng, attempts):
 """Uniform edge-index pair proposals, with invalid proposals as self loops."""
 m=len(edges); accepted=0
 for _ in range(attempts):
  i=rng.randrange(m);j=rng.randrange(m)
  if i==j:continue
  u,v=edges[i];x,y=edges[j]
  if u==x or v==y:continue
  p=(u,y);q=(x,v)
  if p in edge_set or q in edge_set:continue
  edge_set.remove((u,v));edge_set.remove((x,y));edge_set.add(p);edge_set.add(q)
  edges[i]=p;edges[j]=q;accepted+=1
 return accepted

def verify(edges, edge_set, left_deg, right_deg):
 if len(edges)!=len(edge_set) or set(edges)!=edge_set:raise ValueError('Duplicate edge or index mismatch')
 if Counter(u for u,v in edges)!=left_deg or Counter(v for u,v in edges)!=right_deg:raise ValueError('Degree sequence changed')
 if set(left_deg)&set(right_deg):raise ValueError('Node types overlap')

def fixed_metrics(edges, labels, left_deg, right_deg):
 m=len(edges);A=Counter();B=Counter()
 for n,d in left_deg.items():A[labels[n]]+=d
 for n,d in right_deg.items():B[labels[n]]+=d
 internal=sum(labels[u]==labels[v] for u,v in edges)
 keys=A.keys()|B.keys()
 q=internal/m-sum((A[c]+B[c])**2 for c in keys)/(4*m*m)
 qb=internal/m-sum(A[c]*B[c] for c in keys)/(m*m)
 return q,qb,internal

def degree_corr(edges,ld,rd):
 # Pearson correlation of endpoint degrees across edges; degree marginals fixed.
 m=len(edges);x=sum(d*d for d in ld.values())/m;y=sum(d*d for d in rd.values())/m
 vx=sum(d*(d-x)**2 for d in ld.values())/m;vy=sum(d*(d-y)**2 for d in rd.values())/m
 return (sum(ld[u]*rd[v] for u,v in edges)/m-x*y)/math.sqrt(vx*vy) if vx>0 and vy>0 else None

def main():
 root=Path(__file__).resolve().parent.parent;archive=root.parent/'phase1'
 if root.name.lower()!='phase2' or not archive.is_dir():raise SystemExit('Place in phase2/Scripts; phase1 must be sibling.')
 out=root/'Results'/'Step08A_Bipartite_Null_Mixing_Pilot'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True)
 def dump(name,obj):(out/name).write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
 summary={'status':'BLOCKED_OR_ERROR','phase1_write_operations_by_script':0};records=[]
 try:
  if sha(root/'Scripts'/A_SCRIPT)!=A_SHA or sha(root/'Scripts'/B_SCRIPT)!=B_SHA:raise RuntimeError('Step07 script hash mismatch')
  sys.dont_write_bytecode=True
  spec=importlib.util.spec_from_file_location('step07a_frozen',root/'Scripts'/A_SCRIPT);a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
  import networkx as nx
  if platform.python_version()!='3.12.3' or a.version('networkx')!='3.4.2':raise RuntimeError('Environment drift')
  for role,(rel,h) in a.FILES.items():
   if sha(archive/rel)!=h:raise RuntimeError('Frozen Phase1 SHA mismatch: '+role)
  prior=root/'Results'/'Step07B_Leiden_Bipartite_Benchmark'/B_RUN
  for name,h in B_FILES.items():
   if sha(prior/name)!=h:raise RuntimeError('Step07B output hash mismatch: '+name)
  saved=json.loads((prior/'aligned_partitions.json').read_text(encoding='utf-8'))
  types={r['node_id']:r['node_type'].strip().lower() for r in a.read(archive/a.FILES['nodes'][0])};nodes=sorted(types)
  if Counter(types.values())!=Counter({'mrna':4467,'mirna':41}) or nodes!=saved['nodes']:raise RuntimeError('Node alignment mismatch')
  orig=[]
  for r in a.read(archive/a.FILES['edges'][0]):
   u,v=r['source'],r['target']
   if u not in types or v not in types or types[u]==types[v]:raise RuntimeError('Invalid bipartite edge')
   orig.append((u,v) if types[u]=='mrna' else (v,u))
  orig.sort();orig_set=set(orig);m=len(orig)
  if m!=11531 or len(orig_set)!=m:raise RuntimeError('Edge mismatch')
  ld=Counter(u for u,v in orig);rd=Counter(v for u,v in orig)
  if len(ld)!=4467 or len(rd)!=41:raise RuntimeError('Unexpected isolates')
  verify(orig,orig_set,ld,rd)
  G=nx.Graph();G.add_nodes_from(nodes);G.add_edges_from(orig)
  if sorted(map(len,nx.connected_components(G)))!=[6,4502]:raise RuntimeError('Observed component mismatch')
  labels={'historical_acla':{r['node_id']:int(float(r['canonical_community_id'])) for r in a.read(archive/a.FILES['reference'][0])}}
  for method in ['leiden_modularity','barber_refinement']:
   labels[method+'_seed0']=dict(zip(nodes,saved['partitions'][method+'_0']))
  observed={k:dict(zip(['Q','Q_bipartite','internal_edges'],fixed_metrics(orig,l,ld,rd))) for k,l in labels.items()}
  if abs(observed['historical_acla']['Q']-.5022686748930412)>1e-10:raise RuntimeError('Reference Q mismatch')
  for k,l in labels.items():
   met=a.metrics(G,types,l)
   if any(abs(observed[k][v]-met[v])>1e-10 for v in ['Q','Q_bipartite','internal_edges']):raise RuntimeError('Independent objective reconciliation failed: '+k)
  contract={'purpose':'Pilot calibration of bipartite degree-preserving topology null before inferential null runs','script_sha256':sha(Path(__file__)),'phase1_inputs':a.FILES,'step07b_outputs':B_FILES,'seeds':SEEDS,'checkpoints_attempts_per_edge':CHECKPOINTS,'sampling':'Each chain starts at observed sorted edge list. Independently uniformly choose two edge positions with replacement; switch opposite endpoints when distinct and absent. All invalid attempts count as self-loops. Fixed number of proposals, not accepted moves.','component_policy':'Do not constrain component count or original component membership; record connectivity. All nodes and exact bipartite degree sequences preserved.','metrics':['observed edge overlap','preceding checkpoint overlap','acceptance rate','endpoint degree correlation','component count','largest component','fixed reference Q and Barber Q'],'partition_policy':'Historical A-CLA and seed 0 Leiden/Barber fixed in advance for pilot diagnostics; not selected for highest Q. No reoptimization or significance testing in this pilot.','limitations':['Overlap need not reach zero because degrees constrain possible edges','Finite pilot cannot prove stationarity or independence from starting graph','Fixed partitions are discovery-derived; formal null test must rerun optimization on each null to account for selection','No sign, expression, or subject-level null inference.']}
  dump('pilot_contract.json',contract)
  for seed in SEEDS:
   edges=list(orig);es=set(orig);rng=random.Random(seed);previous=set(orig);last=0;total=0
   for cp in CHECKPOINTS:
    attempts=(cp-last)*m;acc=advance(edges,es,rng,attempts);total+=acc;verify(edges,es,ld,rd)
    H=nx.Graph();H.add_nodes_from(nodes);H.add_edges_from(edges);cs=list(map(len,nx.connected_components(H)))
    row={'seed':seed,'attempts_per_edge':cp,'attempts_interval':attempts,'accepted_interval':acc,'acceptance_rate_interval':acc/attempts,'accepted_cumulative':total,'overlap_observed':len(es&orig_set)/m,'overlap_previous_checkpoint':len(es&previous)/m,'endpoint_degree_correlation':degree_corr(edges,ld,rd),'components':len(cs),'largest_component':max(cs),'degree_integrity':'PASS'}
    for k,l in labels.items():
     q,qb,inside=fixed_metrics(edges,l,ld,rd);row.update({k+'_Q':q,k+'_Qb':qb,k+'_internal_edges':inside})
    records.append(row);previous=set(es);last=cp
   print(f'Chain {seed}: {CHECKPOINTS[-1]} proposals/edge; overlap={row["overlap_observed"]:.4f}; degree QC PASS',flush=True)
  a.write(out/'mixing_checkpoints.csv',records,list(records[0]))
  aggregate=[]
  for cp in CHECKPOINTS:
   rr=[r for r in records if r['attempts_per_edge']==cp]
   item={'attempts_per_edge':cp,'chains':len(rr)}
   for k in ['overlap_observed','overlap_previous_checkpoint','acceptance_rate_interval','endpoint_degree_correlation','components','largest_component']+[k+'_'+v for k in labels for v in ['Q','Qb']]:
    vals=[r[k] for r in rr if r[k] is not None];item[k+'_median']=statistics.median(vals) if vals else None;item[k+'_min']=min(vals) if vals else None;item[k+'_max']=max(vals) if vals else None
   aggregate.append(item)
  a.write(out/'mixing_summary.csv',aggregate,list(aggregate[0]))
  summary.update(status='MIXING_PILOT_COMPLETE_REVIEW_REQUIRED',chains=len(SEEDS),checkpoints=len(records),degree_checks_passed=len(records),observed_metrics=observed,observed_degree_correlation=degree_corr(orig,ld,rd),aggregate=aggregate)
 except Exception as e:
  summary['error']=str(e);(out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
 finally:
  dump('step08a_summary.json',summary);bundle=out/'Step08A_review_bundle.zip'
  with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
   for p in sorted(out.iterdir()):
    if p.is_file() and p!=bundle:z.write(p,p.name)
  print('\n=== PHASE II / STEP 08A ===');print('Status:',summary['status']);print('Chains:',summary.get('chains',0),'| Degree checks:',summary.get('degree_checks_passed',0))
  for r in summary.get('aggregate',[]):print(f"{r['attempts_per_edge']} attempts/edge: overlap={r['overlap_observed_median']:.6f}; acceptance={r['acceptance_rate_interval_median']:.6f}; fixed A-CLA Q={r['historical_acla_Q_median']:.6f}")
  if 'error' in summary:print('Error:',summary['error'])
  print('Upload:',bundle);print('Pilot only. No formal null p-values or Phase1 writes.')
 return 0 if summary['status']=='MIXING_PILOT_COMPLETE_REVIEW_REQUIRED' else 1

if __name__=='__main__':raise SystemExit(main())
