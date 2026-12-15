"""Development-only non-oracle signed bipartite initialization pilot.
Run from phase2: py -3.12 Scripts/P2_Step05A_Signed_Initialization_Pilot.py
Requires the Step04B script in Scripts and numpy/scipy/scikit-learn. No Phase1 access.
"""
import argparse, csv, hashlib, json, sys, zipfile
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
from scipy.sparse import hstack
from sklearn.cluster import KMeans
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import adjusted_rand_score, log_loss
from threadpoolctl import threadpool_limits
import P2_Step04B_Signed_Objective_Diagnostic as prev

ROOT=Path(__file__).resolve().parent.parent
MASTER=5202026
K=3
GATE=.01
METHODS=('unsigned','positive_only','negative_only','residual_signed','joint_embedding','gated')

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def fit(X,y,idx):
    if np.unique(y[idx]).size!=2: raise RuntimeError('Single-class sign training set')
    model=LogisticRegression(C=1.,solver='lbfgs',max_iter=1000,tol=1e-7)
    model.fit(X[idx],y[idx])
    if model.n_iter_[0]>=1000: raise RuntimeError('Nonconverged sign model')
    return model

def loss(model,X,y,idx):
    return float(log_loss(y[idx],model.predict_proba(X[idx])[:,1],labels=[0,1]))

def embedding(M,dr,dc):
    A=M/np.sqrt(np.maximum(dr,1))[:,None]/np.sqrt(np.maximum(dc,1))[None,:]
    u,s,vt=np.linalg.svd(A,full_matrices=False)
    return u[:,:K]*np.sqrt(s[:K]),vt[:K,:].T*np.sqrt(s[:K])

def normalize(x):
    return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-12)

def cluster(emb,seed):
    labels=[]
    for e in emb:
        q=KMeans(n_clusters=K,n_init=10,random_state=seed).fit_predict(normalize(e))
        if len(np.unique(q))!=K: raise RuntimeError('Degenerate partition')
        labels.append(q)
    return tuple(labels)

def evaluate(shape,topology,rep,seed):
    n,m,i,j,_,_,signs,parts=prev.make_graph(shape,topology,seed)
    rng=np.random.default_rng(seed+1234567)
    order=rng.permutation(len(i)); a=int(.6*len(i)); b=int(.8*len(i))
    tr,va,te=order[:a],order[a:b],order[b:]
    assert len(set(tr)&set(va))==len(set(tr)&set(te))==len(set(va)&set(te))==0
    base=hstack([prev.onehot(i,n),prev.onehot(j,m)],format='csr')
    T=np.zeros((n,m)); T[i[tr],j[tr]]=1
    dr,dc=T.sum(1),T.sum(0)
    U=embedding(T,dr,dc)
    init=cluster(U,seed)
    rows=[]
    for reg,y in signs.items():
        null=fit(base,y,tr)
        p=null.predict_proba(base[tr])[:,1]
        P=np.zeros_like(T); P[i[tr],j[tr]]=y[tr]
        N=T-P
        R=np.zeros_like(T); R[i[tr],j[tr]]=y[tr]-p
        E=embedding(R,dr,dc)
        J=tuple(np.column_stack([normalize(u),normalize(e)]) for u,e in zip(U,E))
        candidates={'unsigned':init,'positive_only':cluster(embedding(P,dr,dc),seed),
                    'negative_only':cluster(embedding(N,dr,dc),seed),'residual_signed':cluster(E,seed),
                    'joint_embedding':cluster(J,seed)}
        null_val=loss(null,base,y,va)
        scores={}; models={}
        for name,(r,c) in candidates.items():
            X=hstack([base,prev.onehot(r[i]*K+c[j],K*K)],format='csr')
            model=fit(X,y,tr)
            scores[name]=null_val-loss(model,X,y,va)
            models[name]=(model,X)
        # Selection is based only on validation edges, never test edges or planted labels.
        challenger=max(('residual_signed','joint_embedding'),key=lambda name:scores[name])
        chosen=challenger if scores[challenger]>GATE and scores[challenger]-scores['unsigned']>GATE else 'unsigned'
        null_test=loss(null,base,y,te)
        ref_r,ref_c=parts['planted']
        for name in METHODS:
            actual=chosen if name=='gated' else name
            r,c=candidates[actual]; model,X=models[actual]
            ari_r=adjusted_rand_score(ref_r,r); ari_c=adjusted_rand_score(ref_c,c)
            rows.append(dict(graph_id=f'{shape}_{topology}_{rep:02d}',shape=shape,topology=topology,replicate=rep,seed=seed,regime=reg,method=name,selected_candidate=actual,train_edges=len(tr),validation_edges=len(va),test_edges=len(te),ari_row=ari_r,ari_column=ari_c,macro_ari=(ari_r+ari_c)/2,validation_gain=scores[actual],test_gain=null_test-loss(model,X,y,te)))
    return rows

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--smoke-test',action='store_true'); args=ap.parse_args()
    reps=1 if args.smoke_test else 8
    prior=sorted((ROOT/'Results'/'Step04B_Signed_Objective_Diagnostic').glob('*/Step04B_review_bundle.zip'))
    if not args.smoke_test:
        if not prior: raise SystemExit('Step04B review bundle missing')
        with zipfile.ZipFile(prior[-1]) as z:
            s=json.loads(z.read('step04b_summary.json'))
            if z.testzip() or s['objective_evaluations']!=480 or s['independent_graphs']!=32: raise SystemExit('Step04B prerequisite failed')
            contract=json.loads(z.read('diagnostic_contract.json'))
            if contract['script_sha256']!=sha(Path(prev.__file__)): raise SystemExit('Step04B script hash mismatch')
    folder='Step05A_Signed_Initialization_Pilot'+('_SMOKE' if args.smoke_test else '')
    out=ROOT/'Results'/folder/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out.mkdir(parents=True)
    contract=dict(purpose='Non-oracle development initialization diagnostic; no A-CLA optimization',master_seed=MASTER,replicates=reps,shapes=prev.SHAPES,topology=prev.TOPO,regimes=prev.REGIMES,known_K=K,split='60/20/20 observed edges: train embeddings and sign models, validation selection, test evaluation',gate=GATE,gate_rule='choose best residual/joint candidate if validation gain > .01 and improvement over unsigned > .01, else unsigned',methods=METHODS,limitations=['Known K, same generator family, synthetic development only','Test edges share vertices with training; not external validation','Fixed gate is developmental, not confirmatory','No optimization or biological data; no guarantee of ARI noninferiority'],script_sha256=sha(Path(__file__)),generator_sha256=sha(Path(prev.__file__)),previous_sha256=sha(prior[-1]) if prior else None)
    (out/'pilot_contract.json').write_text(json.dumps(contract,indent=2),encoding='utf-8')
    rows=[]
    with threadpool_limits(limits=1):
        for si,shape in enumerate(prev.SHAPES):
            for ti,topology in enumerate(prev.TOPO):
                for rep in range(reps): rows.extend(evaluate(shape,topology,rep,MASTER+si*10000+ti*1000+rep))
                print(f'{shape} / {topology}: {reps} graphs complete',flush=True)
    expected=4*reps*len(prev.REGIMES)*len(METHODS)
    assert len(rows)==expected==len({(r['graph_id'],r['regime'],r['method']) for r in rows})
    assert all(np.isfinite(r['macro_ari']) and np.isfinite(r['test_gain']) for r in rows)
    prev.write_csv(out/'candidate_results.csv',rows)
    pairs=[]
    for gid in sorted({r['graph_id'] for r in rows}):
        for reg in prev.REGIMES:
            q={r['method']:r for r in rows if r['graph_id']==gid and r['regime']==reg}
            a,b=q['gated'],q['unsigned']
            pairs.append(dict(graph_id=gid,shape=a['shape'],topology=a['topology'],regime=reg,selected=a['selected_candidate'],unsigned_ari=b['macro_ari'],gated_ari=a['macro_ari'],delta_ari=a['macro_ari']-b['macro_ari'],unsigned_test_gain=b['test_gain'],gated_test_gain=a['test_gain'],delta_test_gain=a['test_gain']-b['test_gain']))
    prev.write_csv(out/'paired_results.csv',pairs)
    summary=[]
    for shape in prev.SHAPES:
        for topology in prev.TOPO:
            for reg in prev.REGIMES:
                for method in METHODS:
                    q=[r for r in rows if (r['shape'],r['topology'],r['regime'],r['method'])==(shape,topology,reg,method)]
                    summary.append(dict(shape=shape,topology=topology,regime=reg,method=method,graphs=len(q),median_ari=float(np.median([r['macro_ari'] for r in q])),median_test_gain=float(np.median([r['test_gain'] for r in q]))))
    prev.write_csv(out/'family_summary.csv',summary)
    groups={}
    for reg in prev.REGIMES:
        q=[r for r in pairs if r['regime']==reg]; d=np.array([r['delta_ari'] for r in q])
        groups[reg]=dict(graphs=len(q),signed_selected=sum(r['selected']!='unsigned' for r in q),median_delta_ari=float(np.median(d)),improved=int(sum(d>1e-10)),worsened=int(sum(d< -1e-10)),median_delta_test_gain=float(np.median([r['delta_test_gain'] for r in q])))
    result=dict(status='SMOKE_TEST_COMPLETE' if args.smoke_test else 'INITIALIZATION_PILOT_COMPLETE_REVIEW_REQUIRED',independent_graphs=4*reps,evaluations=len(rows),by_regime=groups,acla_executed=False,final_holdout_used=False,phase1_writes=0)
    (out/'step05a_summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    bundle=out/'Step05A_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p!=bundle:z.write(p,p.name)
    print('\n=== PHASE II / STEP 05A ===\nStatus:',result['status'])
    print('Independent graphs:',result['independent_graphs'],'| Evaluations:',len(rows))
    for reg,q in groups.items(): print(f"  {reg}: signed selected {q['signed_selected']}/{q['graphs']}; median delta ARI={q['median_delta_ari']:.6f}; worse={q['worsened']}")
    print('Upload:',bundle,'\nDevelopment only. No A-CLA optimizer or final holdout run.')

if __name__=='__main__': main()
