"""Frozen transfer stress test of Step06A's gated initializer. No Phase1 access.
Run in Phase2: py -3.12 Scripts/P2_Step06B_Sparse_Bipartite_Stress_Test.py
Requires unchanged Step06A, Step05A, Step04B scripts; numpy, scipy, sklearn.
"""
import argparse, csv, hashlib, json, zipfile, sys
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import scipy, sklearn
from scipy.special import expit
from scipy.sparse import hstack
from sklearn.metrics import adjusted_rand_score
from threadpoolctl import threadpool_limits
import P2_Step05A_Signed_Initialization_Pilot as init
import P2_Step04B_Signed_Objective_Diagnostic as gen

ROOT=Path(__file__).resolve().parent.parent
MASTER=6202026
REPS=6
METHODS=('unsigned','positive_only','negative_only','signed_difference','residual_signed','joint_embedding','gated_init')
PRIMARY=('positive_within','negative_within','heterogeneous_blocks')
CONTROLS=('shuffled_positive','shuffled_negative','node_propensity_only')
REGIMES=PRIMARY+('weak_positive',)+CONTROLS
HASHES={'P2_Step06A_Independent_Signed_Validation.py':'5daf0bde6d94e9f3674e0c1e7c30b4722cbc50ff71ce172176474c95699252b0','P2_Step05A_Signed_Initialization_Pilot.py':'a36ded10d0bc70dcc81e01def148832c2441630d50b10be154361b91b2e6bc78','P2_Step04B_Signed_Objective_Diagnostic.py':'da46a5206460a95b231e3b576f1bff4bff5e98292f7cb39a602823d0f9654276'}
PRIOR_SHA='79a1116c181a1cd3cecf6572aa490b09e4e73b8681bacff30e3b92e16644f98b'

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write_json(p,x): p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')
def make_graph(n,m,k,topology,seed):
    rng=np.random.default_rng(seed)
    # Balanced planted groups; row/column degree heterogeneity; expected density matches discovery graph.
    a=rng.permutation(np.arange(n)%k); b=rng.permutation(np.arange(m)%k)
    dr=np.clip(rng.lognormal(0,.55,n),.35,2.4); dc=np.clip(rng.lognormal(0,.55,m),.35,2.4)
    ratio=1. if topology=='neutral' else 2.5
    w=np.where(a[:,None]==b[None,:],ratio,1.)*dr[:,None]*dc[None,:]
    density=11531/(4467*41)
    prob=np.minimum(w*density/w.mean(),.90)
    i,j=np.nonzero(rng.random((n,m))<prob)
    # Match the discovery graph's lack of full-graph isolates by adding one sampled edge for any isolate.
    # The conditioning is explicit, and the same topology is used for every sign regime.
    T=np.zeros((n,m),dtype=bool); T[i,j]=True
    for u in np.flatnonzero(~T.any(axis=1)): T[u,rng.choice(m,p=w[u]/w[u].sum())]=True
    for v in np.flatnonzero(~T.any(axis=0)): T[rng.choice(n,p=w[:,v]/w[:,v].sum()),v]=True
    i,j=np.nonzero(T)
    nuisance=rng.normal(0,1.10,n)[i]+rng.normal(0,1.10,m)[j]
    block=np.where(a[i]==b[j],1.7,-1.7)
    # Mixed block signs (no assumption that negative means between communities).
    H=rng.choice([-1.7,1.7],size=(k,k))
    def draw(s): return (rng.random(len(i))<expit(nuisance+s)).astype(int)
    pos=draw(block); neg=draw(-block)
    signs=dict(positive_within=pos,negative_within=neg,heterogeneous_blocks=draw(H[a[i],b[j]]),weak_positive=draw(.35*block),shuffled_positive=rng.permutation(pos),shuffled_negative=rng.permutation(neg),node_propensity_only=draw(0))
    return i,j,signs,(a,b)

def evaluate(n,m,k,topology,rep,seed):
    init.K=k  # Same frozen algorithm, K supplied equally to all methods; no inference of K.
    i,j,signs,ref=make_graph(n,m,k,topology,seed)
    order=np.random.default_rng(seed+1234567).permutation(len(i))
    a,b,c=(int(x*len(i)) for x in (.50,.65,.80)); tr,va,unused,te=order[:a],order[a:b],order[b:c],order[c:]
    assert len(np.unique(np.concatenate([tr,va,unused,te])))==len(i)
    base=hstack([gen.onehot(i,n),gen.onehot(j,m)],format='csr')
    T=np.zeros((n,m)); T[i[tr],j[tr]]=1; dr,dc=T.sum(1),T.sum(0)
    mask_r,mask_c=dr>0,dc>0
    U=init.embedding(T,dr,dc); unsigned=init.cluster(U,seed)
    gid=f'K{k}_{topology}_{rep:02d}'
    rows=[]
    for regime,y in signs.items():
        null=init.fit(base,y,tr); p=null.predict_proba(base[tr])[:,1]
        P=np.zeros_like(T); P[i[tr],j[tr]]=y[tr]; N=T-P
        R=np.zeros_like(T); R[i[tr],j[tr]]=y[tr]-p
        E=init.embedding(R,dr,dc); J=tuple(np.column_stack([init.normalize(u),init.normalize(e)]) for u,e in zip(U,E))
        parts={'unsigned':unsigned,'positive_only':init.cluster(init.embedding(P,dr,dc),seed),'negative_only':init.cluster(init.embedding(N,dr,dc),seed),'signed_difference':init.cluster(init.embedding(P-N,dr,dc),seed),'residual_signed':init.cluster(E,seed),'joint_embedding':init.cluster(J,seed)}
        fits={}; gains={}; null_va=init.loss(null,base,y,va)
        for name,(r,c) in parts.items():
            X=hstack([base,gen.onehot(r[i]*k+c[j],k*k)],format='csr'); model=init.fit(X,y,tr)
            fits[name]=(X,model); gains[name]=null_va-init.loss(model,X,y,va)
        challenger=max(('residual_signed','joint_embedding'),key=lambda name:gains[name])
        chosen=challenger if gains[challenger]>.01 and gains[challenger]-gains['unsigned']>.01 else 'unsigned'
        null_te=init.loss(null,base,y,te)
        for method in METHODS:
            name=chosen if method=='gated_init' else method
            r,c=parts[name]; X,model=fits[name]
            ar,ac=adjusted_rand_score(ref[0],r),adjusted_rand_score(ref[1],c)
            sr,sc=adjusted_rand_score(ref[0][mask_r],r[mask_r]),adjusted_rand_score(ref[1][mask_c],c[mask_c])
            rows.append(dict(graph_id=gid,k=k,topology=topology,replicate=rep,seed=seed,regime=regime,method=method,selected_init=chosen,edges=len(i),train_edges=len(tr),validation_edges=len(va),unused_edges=len(unused),test_edges=len(te),train_supported_rows=int(mask_r.sum()),train_supported_columns=int(mask_c.sum()),row_coverage=float(mask_r.mean()),column_coverage=float(mask_c.mean()),ari_row=float(ar),ari_column=float(ac),macro_ari=float((ar+ac)/2),supported_ari_row=float(sr),supported_ari_column=float(sc),supported_macro_ari=float((sr+sc)/2),validation_gain=gains[name],test_gain=null_te-init.loss(model,X,y,te)))
    return rows

def summarize(rows,smoke):
    by={(r['graph_id'],r['regime'],r['method']):r for r in rows}
    ids=sorted({r['graph_id'] for r in rows}); strata=[np.array([j for j,g in enumerate(ids) if g.startswith(f'K{k}_{t}_')]) for k in (3,8) for t in ('neutral','informative')]
    rng=np.random.default_rng(6207777 if not smoke else 6297777)
    ix=np.concatenate([rng.choice(s,(4000,len(s)),replace=True) for s in strata],axis=1)
    contrasts={}
    for metric in ('macro_ari','supported_macro_ari'):
        for base,regs in [('unsigned',PRIMARY),('positive_only',PRIMARY),('negative_only',PRIMARY),('signed_difference',PRIMARY),('unsigned',CONTROLS)]:
            vals=np.array([[by[g,r,'gated_init'][metric]-by[g,r,base][metric] for r in regs] for g in ids]); d=vals.mean(axis=1)
            ci=np.quantile(np.median(d[ix],axis=1),[.025,.975]); med=float(np.median(d)); frac=float(np.mean(vals<-.02))
            control=regs==CONTROLS
            passed=(ci[0]>-.02 and frac<=.10) if control else (med>=.02 and ci[0]>0)
            contrasts[f'{metric}_vs_{base}'+('_controls' if control else '')]=dict(median_delta=med,ci=[float(x) for x in ci],case_fraction_worse_by_02=frac,criterion_pass=bool(passed))
    detail=[]
    for k in (3,8):
        for t in ('neutral','informative'):
            for r in REGIMES:
                for m in METHODS:
                    q=[x for x in rows if (x['k'],x['topology'],x['regime'],x['method'])==(k,t,r,m)]
                    detail.append(dict(k=k,topology=t,regime=r,method=m,graphs=len(q),median_macro_ari=float(np.median([x['macro_ari'] for x in q])),median_supported_macro_ari=float(np.median([x['supported_macro_ari'] for x in q])),median_test_gain=float(np.median([x['test_gain'] for x in q])),signed_selected=sum(x['selected_init']!='unsigned' for x in q)))
    coverage=[by[g,PRIMARY[0],'unsigned'] for g in ids]
    gates={k:v['criterion_pass'] for k,v in contrasts.items() if k in ('macro_ari_vs_unsigned','macro_ari_vs_positive_only','macro_ari_vs_unsigned_controls')}
    return contrasts,detail,gates,dict(median_row_coverage=float(np.median([x['row_coverage'] for x in coverage])),median_column_coverage=float(np.median([x['column_coverage'] for x in coverage])),median_edges=float(np.median([x['edges'] for x in coverage])))

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--smoke-test',action='store_true'); args=ap.parse_args(); smoke=args.smoke_test
    for name,digest in HASHES.items():
        if sha(Path(__file__).parent/name)!=digest: raise SystemExit('Frozen dependency mismatch: '+name)
    prior=sorted((ROOT/'Results'/'Step06A_Independent_Signed_Validation').glob('*/Step06A_review_bundle.zip'))
    if not smoke:
        if not prior or sha(prior[-1])!=PRIOR_SHA: raise SystemExit('Verified Step06A bundle not found or hash mismatch')
        with zipfile.ZipFile(prior[-1]) as z:
            s=json.loads(z.read('step06a_summary.json'))
            if z.testzip() or not s['signed_success'] or s['adaptive_success'] or s['evaluations']!=4032: raise SystemExit('Step06A prerequisite failed')
    root=ROOT/'Results'/('Step06B_Sparse_Bipartite_Stress_Test'+('_SMOKE' if smoke else ''))
    if not smoke and list(root.glob('*/frozen_contract.json')): raise SystemExit('Full stress test already initiated; review existing outputs before rerun.')
    out=root/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out.mkdir(parents=True,exist_ok=False)
    n,m=(240,41) if smoke else (4467,41); reps=1 if smoke else REPS; master=6292026 if smoke else MASTER
    contract=dict(purpose='Frozen transfer stress test; no optimizer or biological analysis',shape=[n,m],known_K=[3,8],replicates_per_stratum=reps,topologies=['neutral','informative'],master_seed=master,regimes=REGIMES,methods=METHODS,split='50/15/15/20 train/selection/unused/test, preserving Step06A split proportions',gate=.01,primary_metric='all-node macro ARI; supported-node sensitivity reported separately',acceptance='Same signed gates as Step06A: median graph-level mean paired ARI delta >= .02 and bootstrap lower bound > 0 versus unsigned and positive-only; control lower bound > -.02 and case loss fraction <= .10. Other comparisons descriptive.',limitations=['Synthetic generator remains related to Step06A, not exact degree matching; nonisolates conditioned by extra sampled edges','K supplied to all methods, no K selection','Training isolates receive arbitrary embedding-based labels; all-node and train-supported scores both reported','Shared vertices across split, not patient-level or external validation','No A-CLA novelty claim or method tuning'],smoke=smoke,dependencies=HASHES,prior_bundle_sha256=PRIOR_SHA,script_sha256=sha(__file__),versions=dict(python=sys.version.split()[0],numpy=np.__version__,scipy=scipy.__version__,sklearn=sklearn.__version__))
    write_json(out/'frozen_contract.json',contract)
    rows=[]
    with threadpool_limits(limits=1):
        for ki,k in enumerate((3,8)):
            for ti,t in enumerate(('neutral','informative')):
                for rep in range(reps):
                    rows.extend(evaluate(n,m,k,t,rep,master+ki*10000+ti*1000+rep))
                    print(f'K={k} / {t}: {rep+1}/{reps} graphs',flush=True)
    expected=4*reps*len(REGIMES)*len(METHODS)
    assert len(rows)==expected==len({(r['graph_id'],r['regime'],r['method']) for r in rows})
    assert all(np.isfinite(r['macro_ari']) and np.isfinite(r['supported_macro_ari']) and np.isfinite(r['test_gain']) for r in rows)
    contrasts,detail,gates,coverage=summarize(rows,smoke)
    gen.write_csv(out/'method_results.csv',rows); gen.write_csv(out/'stratum_summary.csv',detail)
    result=dict(status='SMOKE_TEST_COMPLETE' if smoke else 'SPARSE_STRESS_TEST_COMPLETE_REVIEW_REQUIRED',independent_graphs=4*reps,evaluations=len(rows),coverage=coverage,gates=gates,stress_success=all(gates.values()),contrasts=contrasts,smoke=smoke,phase1_writes=0)
    write_json(out/'step06b_summary.json',result)
    bundle=out/'Step06B_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p!=bundle:z.write(p,p.name)
    print('\n=== PHASE II / STEP 06B ===\nStatus:',result['status'])
    print('Independent graphs:',result['independent_graphs'],'| Evaluations:',len(rows))
    print('Median training coverage:',coverage)
    for k,v in gates.items(): print(k, 'PASS' if v else 'FAIL')
    for k,v in contrasts.items(): print(f"  {k}: median delta ARI={v['median_delta']:.6f}; CI={v['ci']}")
    print('Upload:',bundle,'\nSynthetic transfer stress test only; no Phase1 access.')

if __name__=='__main__': main()
