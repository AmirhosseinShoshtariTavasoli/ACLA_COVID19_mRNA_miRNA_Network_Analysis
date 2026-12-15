#!/usr/bin/env python3
"""Step 09B: conditional community stability on saved patient subsamples."""
import hashlib, importlib.util, json, platform, sys, time, traceback, zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

INPUTS = {
 "Scripts/P2_Step07A_Real_Network_Benchmark.py":"2a992d3fa5ebc57ab94e56b2c369f98cc584f4658bf3be52e9964adf1f5f520a",
 "Scripts/P2_Step07B_Leiden_Bipartite_Benchmark.py":"4490bc177733d702e0d191b6d6c9021ea7d7061fa0fae20c43666290cc3f672c",
 "Results/Step07A_Real_Network_Benchmark/20261214T175929_000386Z/aligned_partitions.json":"585fdd8706436a1b941fd9d875ad79f955a6c9ac795b2efa71fdb8a648fbbb37",
 "Results/Step07B_Leiden_Bipartite_Benchmark/20261214T185925_239035Z/aligned_partitions.json":"31f0032748fe0b9f7e966f76ba758e38a114af65fc1f7ee34fb2fbd1138db437",
 "Results/Step09A_Paired_Patient_Resampling/20261214T193633_180561Z/resampled_graphs.npz":"224d96863e2fa40d74bf3ce55fe15fcbe16a27f46223dc620ca3ce9cc61f89d4",
 "Results/Step09A_Paired_Patient_Resampling/20261214T193633_180561Z/graph_index.json":"c73d9a0037a0f3faf01bebb5c9a0179e45bf62d3aaba1146dfda8226e13f0b37",
}
METHODS=["python_louvain","leiden_modularity","barber_refinement"]
SEEDS=list(range(5))
DRAWS=list(range(91000,91050))
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def dump(p,obj):p.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding="utf-8")
def load(p):return json.loads(p.read_text(encoding="utf-8"))
def module_comparison(ref,part):
 """Best Jaccard, penalizing absent reference nodes and novel sample nodes.
 Independent best matches can be many-to-one; not a bijective matching."""
 sizes=Counter(ref.values()); sample_sizes=Counter(part.values())
 active=Counter(ref[n] for n in part if n in ref)
 overlap=Counter((ref[n],c) for n,c in part.items() if n in ref)
 rows=[]
 for c in sorted(sizes):
  opts=[(k,overlap[c,k]) for k in sorted(sample_sizes)]
  k,n=max(opts,key=lambda x:(x[1]/(sizes[c]+sample_sizes[x[0]]-x[1]),-x[0]))
  rows.append(dict(reference_community=int(c),reference_size=sizes[c],reference_nodes_present=active[c],
     reference_coverage=active[c]/sizes[c],best_sample_community=int(k),intersection=n,
     best_sample_size=sample_sizes[k],best_jaccard=n/(sizes[c]+sample_sizes[k]-n),
     reference_recall=n/sizes[c]))
 return rows
def shared_metrics(a,ref,part,subset):
 ns=sorted(set(ref)&set(part)&set(subset))
 x=[ref[n] for n in ns];y=[part[n] for n in ns]
 # Singleton/single-cluster restrictions are uninformative for modality agreement.
 if len(ns)<2 or len(set(x))<2 or len(set(y))<2:return len(ns),None,None
 ari,nmi=a.agreement(x,y)
 return len(ns),float(ari),float(nmi)
def import_frozen(name,p):
 spec=importlib.util.spec_from_file_location(name,p)
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
def main():
 root=Path(__file__).resolve().parent.parent
 if root.name.lower()!="phase2":raise SystemExit("Place script in phase2/Scripts")
 out=root/"Results"/"Step09B_Community_Resampling_Robustness"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
 out.mkdir(parents=True,exist_ok=False)
 summary={"status":"BLOCKED_OR_ERROR","phase1_access_by_script":False}
 rows=[];modules=[];partitions={};failures=[]
 try:
  import numpy as np
  import pandas as pd
  import networkx as nx
  import community as pl
  import igraph as ig
  import leidenalg as la
  paths=[]
  for rel,h in INPUTS.items():
   p=(root/rel).resolve()
   if not p.is_relative_to(root.resolve()) or sha(p)!=h:raise ValueError("Frozen hash mismatch: "+rel)
   paths.append(p)
  sys.dont_write_bytecode=True
  a=import_frozen("frozen07a",paths[0]);b=import_frozen("frozen07b",paths[1])
  versions={k:a.version(k) for k in ["numpy","pandas","networkx","python-louvain","igraph","leidenalg"]}
  expected={"numpy":"1.26.4","pandas":"2.2.2","networkx":"3.4.2","python-louvain":"0.16","igraph":"0.11.5","leidenalg":"0.10.2"}
  if versions!=expected or platform.python_version()!="3.12.3":raise ValueError("Environment drift: "+str(versions))
  dump(out/"resampling_partition_contract.json",dict(script_sha256=sha(Path(__file__)),inputs=INPUTS,packages=versions,python=platform.python_version(),methods=METHODS,seeds=SEEDS,draws=DRAWS,
    design="Refit on each Step09A thresholded binary candidate graph using active nodes only. Compare to same-method same-seed full stable-network partition and historical A-CLA seed42. No A-CLA reruns. Barber initialized by corresponding new Python-Louvain fit.",
    metrics="ARI/NMI on shared active nodes overall and per modality; coverage relative to full reference; best community Jaccard using entire reference and sample module membership (many-to-one). Summarize medians over seeds within draw, then across draws.",
    limitations=["Candidate resample graphs lack nested bootstrap filter; differences reflect patient subsampling, thresholding and filtering differences, not only algorithm stability.","No new DE or normalization; no independent cohort.","No signed optimization.","No acceptance cutoff or formal significance test; descriptive stability."],
    failure_policy="No replacement seeds; record failures and block completed verdict if any run fails or Barber hits cap."))
  old=load(paths[2]);new=load(paths[3]);index=load(paths[5])
  refnodes=old["nodes"];mrna=index["mrna"];mirna=index["mirna"]
  if refnodes!=new["nodes"] or len(set(refnodes))!=4508 or len(refnodes)!=4508:raise ValueError("Reference node mismatch")
  if len(mrna)!=8505 or len(mirna)!=41 or len(set(mrna+mirna))!=8546 or index["seeds"]!=DRAWS:raise ValueError("Graph index mismatch")
  types={n:"mrna" for n in mrna};types.update({n:"mirna" for n in mirna})
  if not set(refnodes)<=set(types) or Counter(types[n] for n in refnodes)!=Counter(mrna=4467,mirna=41):raise ValueError("Reference modality mismatch")
  historical=dict(zip(refnodes,old["partitions"]["historical_acla_42"],strict=True))
  refs={}
  for method in METHODS:
   for seed in SEEDS:
    source=old if method=="python_louvain" else new
    refs[method,seed]=dict(zip(refnodes,source["partitions"][f"{method}_{seed}"],strict=True))
  # Reconcile the saved per-draw edge and modality counts against reviewed Step09A.
  metrics_path=paths[4].parent/"resample_metrics.csv"
  if sha(metrics_path)!=METRICS_SHA:raise ValueError("Step09A metrics hash mismatch")
  counts=pd.read_csv(metrics_path).set_index("seed",verify_integrity=True)
  if set(counts.index)!=set(DRAWS):raise ValueError("Step09A metrics seed mismatch")
  with np.load(paths[4],allow_pickle=False) as arrays:
   if set(arrays.files)!={f"seed_{s}" for s in DRAWS}:raise ValueError("Missing or unexpected resample graph")
   for draw in DRAWS:
    arr=arrays[f"seed_{draw}"]
    if arr.ndim!=2 or arr.shape[1]!=3 or arr.dtype.kind not in "iu" or not len(arr):raise ValueError("Invalid graph array")
    if (arr[:,:2]<0).any() or (arr[:,0]>=len(mrna)).any() or (arr[:,1]>=len(mirna)).any() or not np.isin(arr[:,2],[-1,1]).all():raise ValueError("Invalid graph endpoints or signs")
    es=sorted(tuple(sorted((mrna[i],mirna[j]))) for i,j,_ in arr)
    nodes=sorted({n for edge in es for n in edge}); sidecounts=Counter(types[n] for n in nodes)
    if len(set(es))!=len(es) or len(es)!=int(counts.loc[draw,"selected_edges"]) or any(sidecounts[t]!=int(counts.loc[draw,t+"_nodes"]) for t in ["mrna","mirna"]):raise ValueError("Resample count mismatch")
    G=nx.Graph();G.add_nodes_from(nodes);G.add_edges_from(es)
    ni={n:i for i,n in enumerate(nodes)};edges=[(ni[u],ni[v]) for u,v in es]
    neighbors=[[] for n in nodes]
    for u,v in edges:neighbors[u].append(v);neighbors[v].append(u)
    sides=[int(types[n]=="mirna") for n in nodes]
    igr=ig.Graph(n=len(nodes),edges=edges,directed=False)
    subset={"all":set(nodes),"mrna":set(mrna),"mirna":set(mirna)}
    for seed in SEEDS:
     initial=None
     for method in METHODS:
      rec=dict(draw=draw,seed=seed,method=method,status="FAIL")
      try:
       t=time.perf_counter()
       if method=="python_louvain":
        part={n:int(c) for n,c in pl.best_partition(G,weight="weight",resolution=1,random_state=seed).items()}
        initial=[part[n] for n in nodes]
       elif method=="leiden_modularity":
        labels=la.find_partition(igr,la.ModularityVertexPartition,n_iterations=-1,seed=seed).membership
        part=dict(zip(nodes,map(int,labels),strict=True))
       else:
        if initial is None:raise ValueError("Initializer unavailable")
        labels,trace,converged,gain=b.barber_refine(neighbors,sides,initial,seed)
        if not converged:raise ValueError("Barber sweep cap reached")
        part=dict(zip(nodes,labels,strict=True))
        before=a.metrics(G,types,dict(zip(nodes,initial)))
        after=a.metrics(G,types,part)
        if abs(after["Q_bipartite"]-before["Q_bipartite"]-gain)>1e-10:raise ValueError("Barber gain mismatch")
       rec["runtime_seconds"]=time.perf_counter()-t
       if set(part)!=set(nodes):raise ValueError("Partition coverage mismatch")
       rec.update(a.metrics(G,types,part),active_nodes=len(nodes),active_mrna=sidecounts["mrna"],active_mirna=sidecounts["mirna"])
       for name,reference in [("matched",refs[method,seed]),("historical",historical)]:
        for modality,sub in subset.items():
         n,ari,nmi=shared_metrics(a,reference,part,sub)
         denom=len(set(reference)&sub) if modality!="all" else len(reference)
         rec.update({f"{name}_{modality}_shared":n,f"{name}_{modality}_coverage":n/denom,f"{name}_{modality}_ARI":ari,f"{name}_{modality}_NMI":nmi})
        modules.extend(dict(draw=draw,seed=seed,method=method,reference=name,**m) for m in module_comparison(reference,part))
       rec["status"]="PASS"
       partitions[f"{draw}_{method}_{seed}"]=[part[n] for n in nodes]
      except Exception as exc:
       rec["error"]=repr(exc);failures.append(rec.copy())
      rows.append(rec)
    partitions[f"{draw}_nodes"]=nodes
    if (draw-DRAWS[0]+1)%10==0:print(f"Subsamples {draw-DRAWS[0]+1}/50 complete",flush=True)
  tab=pd.DataFrame(rows);tab.to_csv(out/"partition_runs.csv",index=False)
  mt=pd.DataFrame(modules);mt.to_csv(out/"module_recovery.csv",index=False)
  dump(out/"local_resample_partitions.json",partitions)
  ok=tab[tab.status=="PASS"].copy()
  aggregate={}
  if len(ok):
   cols=[c for c in ok.columns if c.endswith(("_ARI","_NMI","_coverage"))]+["Q","Q_bipartite","communities","active_nodes"]
   perdraw=ok.groupby(["method","draw"])[cols].median().reset_index()
   perdraw.to_csv(out/"per_draw_medians.csv",index=False)
   for method,group in perdraw.groupby("method"):
    aggregate[method]={"draws":len(group),"completed":int((ok.method==method).sum()),**{f"median_{c}":float(group[c].median()) if group[c].notna().any() else None for c in cols}}
   if len(mt):
    hist=mt[mt.reference=="historical"]
    mm=hist.groupby(["method","draw","reference_community"])[["best_jaccard","reference_coverage","reference_recall"]].median().reset_index()
    mm.groupby(["method","reference_community"])[["best_jaccard","reference_coverage","reference_recall"]].median().reset_index().to_csv(out/"historical_module_summary.csv",index=False)
  summary.update(status="COMMUNITY_RESAMPLING_COMPLETE_REVIEW_REQUIRED" if len(rows)==750 and not failures else "INCOMPLETE_REVIEW_REQUIRED",evaluations=len(rows),failed=len(failures),aggregate=aggregate,local_partitions_sha256=sha(out/"local_resample_partitions.json"))
 except Exception as exc:
  summary["error"]=str(exc);(out/"error.txt").write_text(traceback.format_exc(),encoding="utf-8")
 finally:
  dump(out/"step09b_summary.json",summary)
  bundle=out/"Step09B_review_bundle.zip"
  with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as z:
   for p in sorted(out.iterdir()):
    if p.is_file() and p.name not in {bundle.name,"local_resample_partitions.json"}:z.write(p,p.name)
  print("\n=== PHASE II / STEP 09B ===")
  print("Status:",summary["status"]);print("Evaluations:",summary.get("evaluations",0),"| Failed:",summary.get("failed"))
  for method,v in summary.get("aggregate",{}).items():
   print(method,{k:v[k] for k in ["median_matched_all_ARI","median_matched_mrna_ARI","median_matched_mirna_ARI","median_matched_all_coverage","median_historical_all_ARI"]})
  if "error" in summary:print("Error:",summary["error"])
  print("Upload:",bundle)
  print("Conditional community robustness only; no Phase1 access.")
 return 0 if summary["status"]=="COMMUNITY_RESAMPLING_COMPLETE_REVIEW_REQUIRED" else 1
METRICS_SHA="d8dfa2f6d525d63e49ef46e6612beb843221a4569bb9cdfb9d5a8972b7212d81"
if __name__=="__main__":raise SystemExit(main())
