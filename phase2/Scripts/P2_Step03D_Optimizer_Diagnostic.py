#!/usr/bin/env python3
"""Step 03D: diagnose original A-CLA optimizer; no tuning or signed-method runs."""
import csv, hashlib, json, os, platform, random, statistics, subprocess, sys, time, traceback, zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

BASE = "GSE243219_NEW_PROJECT/09_ACLA/D10H_R2_CORRECTED_ORIGINAL_ACLA_RECONCILIATION_TOPOLOGY_FREEZE_20260906_180940/"
SOURCE = BASE+"A-CLA.02.01.Modularity.PUBLICATION_PROVENANCE_COPY.py"
ADJ = BASE+"D10H_ACLA_INPUT_ADJACENCY.csv"
SOURCE_SHA = "ee3c3b735ba6593d5a6af155e599403e697f498b290dc75a39ff0e3ab90b07de"
ADJ_SHA = "51dd8e6d5bfcec0dfef48be679878677e52d5a4de6eea3f7b2f6ef88a85558ee"
PILOT = "Results/Step03C_ACLA_Initializer_Pilot/20261214T154450_970903Z/Step03C_review_bundle.zip"
VERSIONS = {"python":"3.12.3","numpy":"1.26.4","pandas":"2.2.2","networkx":"3.4.2","python-louvain":"0.16"}
PARAMS = dict(iterations=200, alpha0=0.20, alpha_min=0.01, global_w=0.35, patience=10)
EPS = 1e-12
SEEDS = list(range(5))

def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def dump(p,d):
    p.write_text(json.dumps(d,indent=2,allow_nan=False),encoding="utf-8")

def write_csv(p,rows):
    if not rows: return
    with p.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def exact_partition(a,b):
    return set(a)==set(b) and len(set((a[k],b[k]) for k in a))==len(set(a.values()))==len(set(b.values()))

def neighborhood_audit(G, labels):
    """Exact integer numerators for unweighted modularity single-node gains.
    New singleton is also tested, though original A-CLA cannot propose it.
    """
    import networkx as nx
    m=G.number_of_edges()
    degrees=dict(G.degree())
    totals=Counter()
    for u,k in degrees.items(): totals[labels[u]]+=k
    positive_nodes=positive_moves=singleton_nodes=0
    best=0; check_move=None; all_cands=0
    for u,k in degrees.items():
        a=labels[u]; counts=Counter(labels[v] for v in G[u])
        vals=[]
        for b in counts:
            if b==a: continue
            num=2*m*(counts[b]-counts[a])-k*(totals[b]-totals[a]+k)
            vals.append(num); all_cands+=1
            if num>0:
                positive_moves+=1
                if num>best: best=num; check_move=(u,b,num)
        positive_nodes+=any(v>0 for v in vals)
        singleton_nodes+= (2*m*(-counts[a])-k*(0-totals[a]+k)>0)
        if check_move is None and vals:
            b=next(b for b in counts if b!=a)
            check_move=(u,b,2*m*(counts[b]-counts[a])-k*(totals[b]-totals[a]+k))
    # Check formula against direct modularity recomputation on one deterministic candidate.
    err=None
    if check_move:
        u,b,num=check_move
        def q(p):
            sets={}
            for n,c in p.items(): sets.setdefault(c,set()).add(n)
            return nx.community.modularity(G,list(sets.values()),weight=None)
        p=labels.copy(); p[u]=b
        err=abs(q(p)-q(labels)-num/(2*m*m))
        if err>EPS: raise RuntimeError("Single-node gain formula mismatch")
    return dict(candidate_moves=all_cands,positive_neighbor_moves=positive_moves,
                nodes_with_positive_neighbor_move=positive_nodes,
                nodes_with_positive_singleton_move=singleton_nodes,
                max_positive_neighbor_delta_Q=best/(2*m*m),formula_check_abs_error=err)

def instrument(s):
    """Add observers only. Original scores, choices, RNG and stop rules unchanged."""
    edits=[
        ("    for it in range(1, iterations + 1):\n        changed = False",
         "    TRACE_INITIAL.update(labels)\n    for it in range(1, iterations + 1):\n        changed = False\n"
         "        obs = dict(iteration=it, start_Q=current_modularity(G, labels), best_start_Q=best_q, alpha=alpha, "
         "nodes_with_improving_candidate=0, nodes_with_gain_above_best=0, "
         "nodes_with_improvement_but_no_gain_above_best=0, moves=0, improving_moves=0, "
         "worsening_moves=0, neutral_moves=0, max_Q_after_move=current_modularity(G, labels))"),
        ("            global_scores = {}\n", "            global_scores = {}\n            candidate_q = {}\n"),
        ("                q_c = try_move_label(G, labels, n, c)\n",
         "                q_c = try_move_label(G, labels, n, c)\n                candidate_q[c] = q_c\n"),
        ("            # Normalize both signals to [0,1]",
         "            actual_q = candidate_q[labels[n]]\n"
         "            has_gain = any(q > actual_q + TRACE_EPS for q in candidate_q.values())\n"
         "            above_best = any(q > best_q + TRACE_EPS for q in candidate_q.values())\n"
         "            obs['nodes_with_improving_candidate'] += int(has_gain)\n"
         "            obs['nodes_with_gain_above_best'] += int(above_best)\n"
         "            obs['nodes_with_improvement_but_no_gain_above_best'] += int(has_gain and not above_best)\n"
         "            # Normalize both signals to [0,1]"),
        ("            if choice != labels[n]:\n                labels[n] = choice",
         "            if choice != labels[n]:\n"
         "                d = candidate_q[choice] - actual_q\n"
         "                obs['moves'] += 1\n"
         "                obs['improving_moves'] += int(d > TRACE_EPS)\n"
         "                obs['worsening_moves'] += int(d < -TRACE_EPS)\n"
         "                obs['neutral_moves'] += int(abs(d) <= TRACE_EPS)\n"
         "                obs['max_Q_after_move'] = max(obs['max_Q_after_move'], candidate_q[choice])\n"
         "                labels[n] = choice"),
        ("        # cool down exploration",
         "        obs.update(end_Q=q, best_end_Q=best_q, no_improve=no_improve, changed=changed)\n"
         "        TRACE.append(obs)\n"
         "        # cool down exploration")]
    for old,new in edits:
        if s.count(old)!=1: raise RuntimeError("Instrumentation anchor mismatch: "+old[:70])
        s=s.replace(old,new,1)
    return s

def worker(out,archive,pilot):
    import importlib.metadata as md
    import numpy as np
    import pandas
    import networkx as nx
    import community
    ver=dict(python=platform.python_version(),**{p:md.version(p) for p in VERSIONS if p!="python"})
    if ver!=VERSIONS: raise RuntimeError("Environment changed: "+str(ver))
    if sha(archive/SOURCE)!=SOURCE_SHA or sha(archive/ADJ)!=ADJ_SHA:
        raise RuntimeError("Frozen archive SHA-256 mismatch")
    with zipfile.ZipFile(pilot) as z:
        if z.testzip() is not None: raise RuntimeError("Pilot bundle CRC failure")
        contract=json.loads(z.read("pilot_contract.json"))
        if contract["inputs"]!={"source.py":SOURCE_SHA,"adjacency.csv":ADJ_SHA} or contract["parameters"]!=PARAMS or contract["versions"]!=VERSIONS or contract["seeds"]!=SEEDS:
            raise RuntimeError("Pilot contract mismatch")
        if hashlib.sha256(z.read("source.py")).hexdigest()!=SOURCE_SHA: raise RuntimeError("Pilot source mismatch")
        saved={s:{m:json.loads(z.read(f"{m}_seed{s}.json")) for m in ("acla","louvain")} for s in SEEDS}
    original=(archive/SOURCE).read_text(encoding="utf-8-sig")
    patched=instrument(original)
    (out/"instrumented_source.py").write_text(patched,encoding="utf-8")
    ns={"__name__":"acla_diagnostic","TRACE":[],"TRACE_INITIAL":{},"TRACE_EPS":EPS}
    exec(compile(patched,"instrumented_source.py","exec"),ns)
    if not ns["HAS_LOUVAIN"]: raise RuntimeError("Louvain unavailable")
    G=ns["make_graph"](ns["load_adjacency"](archive/ADJ),True)
    if (len(G),G.number_of_edges())!=(4508,11531): raise RuntimeError("Graph size mismatch")
    rows=[]
    for s in SEEDS:
        a,b=saved[s]["acla"],saved[s]["louvain"]
        if not exact_partition(a["labels"],b["labels"]) or set(b["labels"])!=set(G): raise RuntimeError("Pilot partition mismatch")
        q=ns["current_modularity"](G,b["labels"])
        if abs(q-b["modularity"])>1e-10: raise RuntimeError("Pilot Q mismatch")
        rows.append(dict(seed=s,initial_Q=q,**neighborhood_audit(G,b["labels"])))
    write_csv(out/"initializer_local_optimality.csv",rows)
    print("Initializer single-node audit complete. Tracing original seed 0...",flush=True)
    random.seed(0); np.random.seed(0)
    t=time.perf_counter()
    labels,_,q=ns["acla_modularity"](G,seed=0,**PARAMS)
    elapsed=time.perf_counter()-t
    trace=ns["TRACE"]
    write_csv(out/"optimizer_sweep_trace.csv",trace)
    match_init=exact_partition(ns["TRACE_INITIAL"],saved[0]["louvain"]["labels"])
    match_final=exact_partition(labels,saved[0]["acla"]["labels"])
    match_q=abs(q-saved[0]["acla"]["modularity"])<=1e-10
    if not trace or not (match_init and match_final and match_q):
        raise RuntimeError("Instrumented replay does not match pilot; trace not accepted")
    summary=dict(step="P2-Step03D",status="DIAGNOSTIC_COMPLETE_REVIEW_REQUIRED",
        versions=ver,trace_seed=0,initializer_seeds=SEEDS,trace_sweeps=len(trace),
        initializer_match=match_init,final_partition_match=match_final,final_Q_match=match_q,
        seeds_with_positive_neighbor_moves=sum(r["positive_neighbor_moves"]>0 for r in rows),
        seeds_with_positive_singleton_moves=sum(r["nodes_with_positive_singleton_move"]>0 for r in rows),
        initial_Q=trace[0]["start_Q"],final_Q=q,lowest_sweep_end_Q=min(r["end_Q"] for r in trace),
        highest_observed_within_sweep_Q=max(r["max_Q_after_move"] for r in trace),
        trace_elapsed_seconds=elapsed,source_sha256=SOURCE_SHA,adjacency_sha256=ADJ_SHA,
        archive_write_operations_by_script=0)
    for k in ["moves","improving_moves","worsening_moves","neutral_moves","nodes_with_improving_candidate",
              "nodes_with_gain_above_best","nodes_with_improvement_but_no_gain_above_best"]:
        summary["total_"+k]=sum(r[k] for r in trace)
    dump(out/"step03d_summary.json",summary)

def main():
    root=Path(__file__).resolve().parent.parent
    out=root/"Results"/"Step03D_Optimizer_Diagnostic"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out.mkdir(parents=True)
    dump(out/"diagnostic_contract.json",dict(scope="Descriptive, one instrumented seed-0 replay; five saved initializer local-move audits; no method tuning",seed=0,parameters=PARAMS,versions=VERSIONS,source_sha256=SOURCE_SHA,adjacency_sha256=ADJ_SHA,pilot=PILOT,tolerance=EPS,script_sha256=sha(Path(__file__))))
    try:
        env=os.environ.copy(); env.update(PYTHONHASHSEED="0",PYTHONDONTWRITEBYTECODE="1"); env.pop("PYTHONPATH",None)
        subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),"--worker",str(out),str(root.parent/"phase1"),str(root/PILOT)],cwd=out,env=env,check=True,timeout=3600)
    except Exception as e:
        dump(out/"step03d_summary.json",dict(step="P2-Step03D",status="BLOCKED_OR_ERROR",error=str(e)))
        (out/"error.txt").write_text(traceback.format_exc(),encoding="utf-8")
    summary=json.loads((out/"step03d_summary.json").read_text(encoding="utf-8"))
    bundle=out/"Step03D_review_bundle.zip"
    with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p!=bundle: z.write(p,p.name)
    print("\n=== PHASE II / STEP 03D ===")
    print("Status:",summary["status"])
    if "trace_sweeps" in summary:
        print("Initializer seeds with improving neighbor moves:",summary["seeds_with_positive_neighbor_moves"],"/ 5")
        print("Trace sweeps:",summary["trace_sweeps"],"| Replay match:",summary["final_partition_match"])
        print("Improving / worsening moves:",summary["total_improving_moves"],"/",summary["total_worsening_moves"])
        print("Initial / final Q:",summary["initial_Q"],"/",summary["final_Q"])
        print("Lowest sweep-end Q:",summary["lowest_sweep_end_Q"])
        print("Improvement candidates hidden by best-Q reference:",summary["total_nodes_with_improvement_but_no_gain_above_best"])
    else: print("Error:",summary.get("error"))
    print("Upload:",bundle)
    return 0 if summary["status"]=="DIAGNOSTIC_COMPLETE_REVIEW_REQUIRED" else 1

if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--worker": worker(*map(Path,sys.argv[2:]))
    else: raise SystemExit(main())
