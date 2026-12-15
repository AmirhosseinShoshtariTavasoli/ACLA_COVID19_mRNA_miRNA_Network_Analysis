"""Phase II Step 04B: development-only signed objective identifiability.
Run from phase2: py -3.12 Scripts/P2_Step04B_Signed_Objective_Diagnostic.py
No Phase1 data are read or modified. Requires numpy, scipy, scikit-learn.
"""
import csv, json, hashlib, sys, zipfile, argparse
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import scipy
from scipy.special import expit
from scipy.sparse import csr_matrix, hstack
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, adjusted_rand_score
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parent.parent
MASTER = 4202026
SHAPES = {"balanced": (120,120), "imbalanced": (180,36)}
TOPO = {"neutral": (.20,.20), "informative": (.32,.14)}
REGIMES = ("positive_within","negative_within","shuffled_positive_within",
           "shuffled_negative_within","node_propensity_only")
PARTITIONS = ("planted","perturbed","random")
K = 3
C = 1.0
THRESHOLD = .01  # descriptive only; not a final acceptance threshold

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def write_csv(p, rows):
    with p.open("w", newline="", encoding="utf-8") as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)

def labels(n,rng):
    y=np.arange(n)%K
    rng.shuffle(y)
    return y

def perturb(y,rng):
    a=y.copy()
    ix=rng.choice(len(y),size=int(.30*len(y)),replace=False)
    a[ix]=rng.permutation(a[ix])
    return a

def make_graph(shape,topology,seed):
    rng=np.random.default_rng(seed)
    n,m=SHAPES[shape]; p_in,p_out=TOPO[topology]
    a,b=labels(n,rng),labels(m,rng)
    same=a[:,None]==b[None,:]
    dr=np.clip(rng.lognormal(0,.35,n),.45,2)
    dc=np.clip(rng.lognormal(0,.35,m),.45,2)
    prob=np.clip(np.where(same,p_in,p_out)*dr[:,None]*dc[None,:],0,.95)
    i,j=np.nonzero(rng.random((n,m))<prob)
    if len(i)<20: raise RuntimeError("Insufficient edges")
    # Separate dyads across train/test; no test signs used in model fitting.
    order=rng.permutation(len(i)); cut=int(.70*len(i))
    tr,te=order[:cut],order[cut:]
    within=a[i]==b[j]
    # Node-specific sign propensity is a nuisance, even under planted signal.
    nuisance=rng.normal(0,.9,n)[i]+rng.normal(0,.9,m)[j]
    block=np.where(within,1.7,-1.7)
    pos=(rng.random(len(i))<expit(nuisance+block)).astype(int)
    neg=(rng.random(len(i))<expit(nuisance-block)).astype(int)
    node=(rng.random(len(i))<expit(nuisance)).astype(int)
    signs={"positive_within":pos,"negative_within":neg,
           "shuffled_positive_within":rng.permutation(pos),
           "shuffled_negative_within":rng.permutation(neg),
           "node_propensity_only":node}
    parts={"planted":(a,b),"perturbed":(perturb(a,rng),perturb(b,rng)),
           "random":(rng.permutation(a),rng.permutation(b))}
    return n,m,i,j,tr,te,signs,parts

def onehot(cols,width):
    return csr_matrix((np.ones(len(cols)),(np.arange(len(cols)),cols)),
                      shape=(len(cols),width))

def fit_score(X,y,tr,te):
    if np.unique(y[tr]).size!=2: raise RuntimeError("Single-class training signs")
    model=LogisticRegression(C=C,solver="lbfgs",max_iter=1000,tol=1e-7)
    model.fit(X[tr],y[tr])
    if model.n_iter_[0]>=model.max_iter: raise RuntimeError("Nonconverged logistic fit")
    pred=model.predict_proba(X[te])[:,1]
    return float(log_loss(y[te],pred,labels=[0,1]))

def evaluate(shape,topology,rep,seed):
    n,m,i,j,tr,te,signs,parts=make_graph(shape,topology,seed)
    base=hstack([onehot(i,n),onehot(j,m)],format="csr")
    ref_a,ref_b=parts["planted"]
    xs={k:hstack([base,onehot(a[i]*K+b[j],K*K)],format="csr")
        for k,(a,b) in parts.items()}
    rows=[]
    for regime,y in signs.items():
        null=fit_score(base,y,tr,te)
        for k,(a,b) in parts.items():
            loss=fit_score(xs[k],y,tr,te)
            rows.append(dict(graph_id=f"{shape}_{topology}_{rep:02d}",
                shape=shape,topology=topology,replicate=rep,seed=seed,
                regime=regime,partition=k,edges=len(i),train_edges=len(tr),
                test_edges=len(te),positive_fraction=float(y.mean()),
                train_positive_fraction=float(y[tr].mean()),
                test_positive_fraction=float(y[te].mean()),
                macro_ari_to_planted=float((adjusted_rand_score(ref_a,a)+adjusted_rand_score(ref_b,b))/2),
                node_only_logloss=null,node_plus_block_logloss=loss,
                delta_logloss=null-loss))
    return rows

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--smoke-test",action="store_true",help="one graph per family; separate output")
    args=ap.parse_args()
    reps=1 if args.smoke_test else 8
    previous_root=ROOT/"Results"/"Step04A_Signed_Representation_Diagnostic"
    previous=sorted(previous_root.glob("*/Step04A_review_bundle.zip"))
    if not args.smoke_test and not previous:
        raise SystemExit("Step04A review bundle not found in local Results directory")
    if previous:
        with zipfile.ZipFile(previous[-1]) as z:
            s=json.loads(z.read("step04a_summary.json"))
            if z.testzip() or s["independent_graphs"]!=32 or s["unsigned_invariance"]!="PASS":
                raise SystemExit("Step04A prerequisite failed")
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    folder="Step04B_Signed_Objective_Diagnostic"+("_SMOKE" if args.smoke_test else "")
    out=ROOT/"Results"/folder/stamp
    out.mkdir(parents=True,exist_ok=False)
    contract=dict(purpose="Development-only conditional sign objective identifiability; not A-CLA or final validation",
        master_seed=MASTER,shapes=SHAPES,topology=TOPO,replicates=reps,regimes=REGIMES,
        communities=K,partitions=PARTITIONS,split="70/30 random observed edges, common split across regimes and partitions",
        sign_model="Ridge logistic row and column one-hot effects; augmented model adds bipartite block-pair one-hot effects",
        ridge_C=C,sign_signal="logit +/-1.7 within vs between, independent row/column N(0,0.9) nuisance",
        primary_metric="Held-out logloss(node-only) minus logloss(node+block), nats/edge; positive favors block signal",
        threshold_descriptive_only=THRESHOLD,perturbation="shuffle 30% of each modality's labels, preserving counts; random preserves counts",
        limitations=["Planted labels are oracle diagnostic only", "Conditional signs on observed edges only, not topology likelihood",
                     "Node effects are regularized, not exact degree correction", "Random edge split shares vertices; not external cohort validation",
                     "Only synthetic development data; no optimizer runs; no final holdout"],
        previous_sha256=sha(previous[-1]) if previous else None,
        script_sha256=sha(Path(__file__)),versions={"python":sys.version.split()[0],
        "numpy":np.__version__,"scipy":scipy.__version__,"scikit-learn":sklearn.__version__})
    (out/"diagnostic_contract.json").write_text(json.dumps(contract,indent=2),encoding="utf-8")
    rows=[]
    with threadpool_limits(limits=1):
        for si,shape in enumerate(SHAPES):
            for ti,topology in enumerate(TOPO):
                for rep in range(reps):
                    seed=MASTER+si*10000+ti*1000+rep
                    rows.extend(evaluate(shape,topology,rep,seed))
                print(f"{shape} / {topology}: {reps} graphs complete",flush=True)
    expected=4*reps*len(REGIMES)*len(PARTITIONS)
    assert len(rows)==expected
    assert len({(r["graph_id"],r["regime"],r["partition"]) for r in rows})==expected
    assert all(np.isfinite(r["delta_logloss"]) for r in rows)
    write_csv(out/"objective_results.csv",rows)
    summary=[]
    for shape in SHAPES:
      for topology in TOPO:
        for regime in REGIMES:
          for part in PARTITIONS:
            sub=[r for r in rows if (r["shape"],r["topology"],r["regime"],r["partition"])==(shape,topology,regime,part)]
            vals=np.array([r["delta_logloss"] for r in sub])
            summary.append(dict(shape=shape,topology=topology,regime=regime,partition=part,
                independent_graphs=len(sub),median_delta=float(np.median(vals)),mean_delta=float(vals.mean()),
                above_zero=int(sum(vals>0)),above_descriptive_threshold=int(sum(vals>THRESHOLD))))
    write_csv(out/"family_summary.csv",summary)
    paired=[]
    for gid in sorted({r["graph_id"] for r in rows}):
      for regime in REGIMES:
        a={r["partition"]:r for r in rows if r["graph_id"]==gid and r["regime"]==regime}
        q=a["planted"]
        paired.append(dict(graph_id=gid,shape=q["shape"],topology=q["topology"],regime=regime,
            planted_gain=q["delta_logloss"],perturbed_gain=a["perturbed"]["delta_logloss"],
            random_gain=a["random"]["delta_logloss"],planted_minus_perturbed=q["delta_logloss"]-a["perturbed"]["delta_logloss"],
            planted_minus_random=q["delta_logloss"]-a["random"]["delta_logloss"]))
    write_csv(out/"paired_objective_differences.csv",paired)
    planted=[r for r in rows if r["partition"]=="planted"]
    result=dict(status="SMOKE_TEST_COMPLETE" if args.smoke_test else "OBJECTIVE_DIAGNOSTIC_COMPLETE_REVIEW_REQUIRED",
        independent_graphs=4*reps,sign_instances=4*reps*len(REGIMES),objective_evaluations=len(rows),
        by_regime={reg:{"median_planted_gain":float(np.median([r["delta_logloss"] for r in planted if r["regime"]==reg])),
                        "above_descriptive_threshold":sum(r["delta_logloss"]>THRESHOLD for r in planted if r["regime"]==reg),
                        "graphs":4*reps} for reg in REGIMES},
        real_network_used=False,acla_executed=False,final_holdout_used=False,phase1_writes=0)
    (out/"step04b_summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    bundle=out/"Step04B_review_bundle.zip"
    with zipfile.ZipFile(bundle,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p!=bundle:z.write(p,p.name)
    print("\n=== PHASE II / STEP 04B ===")
    print("Status:",result["status"])
    print("Independent graphs:",result["independent_graphs"],"| Objective evaluations:",len(rows))
    for reg,v in result["by_regime"].items():
        print(f"  {reg}: median gain={v['median_planted_gain']:.6f}; >.01: {v['above_descriptive_threshold']}/{v['graphs']}")
    print("Upload:",bundle)
    print("Development only. No A-CLA execution or final holdout evaluation.")

if __name__=="__main__":
    main()
