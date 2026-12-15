"""Development-only monotone adaptive cellular optimizer pilot; no Phase1 access.
Run: py -3.12 Scripts/P2_Step05B_Adaptive_Optimizer_Pilot.py
Requires existing Step05A and Step04B scripts and packages.
"""
import argparse, hashlib, json, time, zipfile, sys
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
from scipy.sparse import hstack
from sklearn.metrics import adjusted_rand_score
from threadpoolctl import threadpool_limits
import P2_Step05A_Signed_Initialization_Pilot as init
import P2_Step04B_Signed_Objective_Diagnostic as gen
ROOT=Path(__file__).resolve().parent.parent
MASTER=5302026; K=init.K; SWEEPS=12; TOL=1e-12
METHODS=('initialization','uniform','adaptive','greedy')
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def blocks(M,r,c): return np.eye(K)[r].T@M@np.eye(K)[c]
def score(S,signed):
    C,R,V=S; total=C.sum(); E=np.outer(C.sum(1),C.sum(0))/total; ix=C>0
    q=np.sum(C[ix]*np.log(C[ix]/E[ix]))/total
    # Quadratic approximation to conditional sign block likelihood gain.
    return float(q+(.5*np.sum(R*R/(np.maximum(V,0)+1))/total if signed else 0))
def optimize(mats,r0,c0,signed,method,seed,sweeps=SWEEPS):
    r,c=r0.copy(),c0.copy(); labels=[r,c]; S=np.stack([blocks(M,r,c) for M in mats]); q0=q=score(S,signed)
    rng=np.random.default_rng(seed); order_rng=np.random.default_rng(seed+999)
    probs=[np.full((len(r),K),1/K),np.full((len(c),K),1/K)]; counts=[np.bincount(r,minlength=K),np.bincount(c,minlength=K)]
    accepted=ev=vis=0; trace=[]; alpha=.2; started=time.perf_counter()
    if method=='initialization': return r,c,q0,q,0,0,0,0.,[]
    for sweep in range(sweeps):
        qs=q; ac0=accepted; ev0=ev
        for v in order_rng.permutation(len(r)+len(c)):
            side=int(v>=len(r)); idx=int(v-len(r) if side else v); a=int(labels[side][idx]); vis+=1
            if counts[side][a]<=1: continue
            actions=np.array([k for k in range(K) if k!=a])
            if method!='greedy':
                p=probs[side][idx,actions] if method=='adaptive' else np.ones(len(actions))
                actions=np.array([rng.choice(actions,p=p/p.sum())])
            other=labels[1-side]
            vectors=np.stack([np.bincount(other,weights=M[:,idx] if side else M[idx,:],minlength=K) for M in mats])
            best=None; best_q=q; best_S=None
            for b in actions:
                b=int(b); trial=S.copy()
                if side: trial[:,:,a]-=vectors; trial[:,:,b]+=vectors
                else: trial[:,a,:]-=vectors; trial[:,b,:]+=vectors
                trial[0]=np.maximum(trial[0],0.)
                val=score(trial,signed); ev+=1
                if val>best_q+TOL: best=b; best_q=val; best_S=trial
            if method=='adaptive':
                b=int(actions[0]); p=probs[side][idx]; p*=1-alpha
                if best is not None: p[b]+=alpha
                else: p+=alpha/(K-1); p[b]-=alpha/(K-1)
                p[:]=.98*p+.02/K; p[:]/=p.sum()
            if best is not None:
                labels[side][idx]=best; counts[side][a]-=1; counts[side][best]+=1; S=best_S; q=best_q; accepted+=1
        exact=np.stack([blocks(M,r,c) for M in mats]); check=score(exact,signed)
        if not np.allclose(S,exact,rtol=1e-8,atol=1e-8) or abs(check-q)>1e-9 or check<qs-1e-10: raise RuntimeError('Objective audit failed')
        S=exact; q=check
        trace.append(dict(sweep=sweep+1,objective=q,accepted=accepted-ac0,evaluations=ev-ev0,alpha=alpha if method=='adaptive' else ''))
        if method=='adaptive': alpha=float(np.clip(.05+.25*(1-(accepted-ac0)/(len(r)+len(c))),.05,.30))
    if q<q0-1e-10 or min(counts[0])<1 or min(counts[1])<1: raise RuntimeError('Invalid final partition')
    return r,c,q0,q,accepted,ev,vis,time.perf_counter()-started,trace

def evaluate(shape,topology,rep,seed,sweeps=SWEEPS):
    n,m,i,j,_,_,signs,parts=gen.make_graph(shape,topology,seed)
    rng=np.random.default_rng(seed+1234567); order=rng.permutation(len(i)); a=int(.6*len(i)); b=int(.8*len(i)); tr,va,te=order[:a],order[a:b],order[b:]
    base=hstack([gen.onehot(i,n),gen.onehot(j,m)],format='csr'); T=np.zeros((n,m)); T[i[tr],j[tr]]=1; dr,dc=T.sum(1),T.sum(0)
    U=init.embedding(T,dr,dc); unsigned=init.cluster(U,seed); rows=[]; traces=[]
    for reg,y in signs.items():
        null=init.fit(base,y,tr); p=null.predict_proba(base[tr])[:,1]; R=np.zeros_like(T); V=np.zeros_like(T); R[i[tr],j[tr]]=y[tr]-p; V[i[tr],j[tr]]=p*(1-p)
        E=init.embedding(R,dr,dc); J=tuple(np.column_stack([init.normalize(u),init.normalize(e)]) for u,e in zip(U,E))
        candidates={'unsigned':unsigned,'residual_signed':init.cluster(E,seed),'joint_embedding':init.cluster(J,seed)}
        null_val=init.loss(null,base,y,va); null_test=init.loss(null,base,y,te)
        def design(r,c): return hstack([base,gen.onehot(r[i]*K+c[j],K*K)],format='csr')
        gains={}
        for name,(r,c) in candidates.items():
            X=design(r,c); model=init.fit(X,y,tr); gains[name]=null_val-init.loss(model,X,y,va)
        challenger=max(('residual_signed','joint_embedding'),key=lambda name:gains[name]); chosen=challenger if gains[challenger]>init.GATE and gains[challenger]-gains['unsigned']>init.GATE else 'unsigned'
        r0,c0=candidates[chosen]; ref_r,ref_c=parts['planted']; gid=f'{shape}_{topology}_{rep:02d}'
        for method in METHODS:
            r,c,q0,q,acc,ev,vis,sec,trace=optimize((T,R,V),r0,c0,chosen!='unsigned',method,seed+7654321,sweeps)
            X=design(r,c); model=init.fit(X,y,tr); ar,ac=adjusted_rand_score(ref_r,r),adjusted_rand_score(ref_c,c)
            rows.append(dict(graph_id=gid,shape=shape,topology=topology,replicate=rep,seed=seed,regime=reg,method=method,selected=chosen,train_edges=len(tr),validation_edges=len(va),test_edges=len(te),objective_initial=q0,objective_final=q,delta_objective=q-q0,ari_row=ar,ari_column=ac,macro_ari=(ar+ac)/2,test_gain=null_test-init.loss(model,X,y,te),accepted=acc,evaluations=ev,visits=vis,runtime_seconds=sec))
            traces.extend(dict(graph_id=gid,regime=reg,method=method,**t) for t in trace)
    return rows,traces

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--smoke-test',action='store_true'); args=ap.parse_args(); reps=1 if args.smoke_test else 4; sweeps=2 if args.smoke_test else SWEEPS
    prior=sorted((ROOT/'Results'/'Step05A_Signed_Initialization_Pilot').glob('*/Step05A_review_bundle.zip'))
    if not args.smoke_test:
        if not prior: raise SystemExit('Step05A review bundle missing')
        with zipfile.ZipFile(prior[-1]) as z:
            s=json.loads(z.read('step05a_summary.json')); c=json.loads(z.read('pilot_contract.json'))
            if z.testzip() or s['independent_graphs']!=32 or s['evaluations']!=960 or c['script_sha256']!=sha(Path(init.__file__)) or c['generator_sha256']!=sha(Path(gen.__file__)): raise SystemExit('Step05A prerequisite failed')
    folder='Step05B_Adaptive_Optimizer_Pilot'+('_SMOKE' if args.smoke_test else ''); out=ROOT/'Results'/folder/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out.mkdir(parents=True)
    contract=dict(purpose='Development optimizer comparison; not final SB-A-CLA',master_seed=MASTER,replicates=reps,shapes=gen.SHAPES,topology=gen.TOPO,regimes=gen.REGIMES,methods=METHODS,known_K=K,sweeps=sweeps,split='60/20/20 observed edges',objective='Training topology block mutual information + gated regularized quadratic conditional sign score (weight 1)',acceptance='Immediate objective improvement >1e-12; preserve nonempty groups; verify exact sufficient statistics each sweep',adaptive='Linear reward/penalty for noncurrent action; 2% uniform exploration; alpha .20 then .05+.25*(1-accepted/visits)',comparison='Same starting partition and sweep count; uniform and adaptive one proposal per visit; greedy all alternatives; record actual evaluation counts',limitations=['Known K, same generator family','Surrogate not exact logistic likelihood','Test edges share vertices','Greedy can use more evaluations','No final holdout or biological claim'],script_sha256=sha(Path(__file__)),initialization_sha256=sha(Path(init.__file__)),generator_sha256=sha(Path(gen.__file__)),previous_sha256=sha(prior[-1]) if prior else None,python=sys.version.split()[0],numpy=np.__version__)
    (out/'pilot_contract.json').write_text(json.dumps(contract,indent=2),encoding='utf-8'); rows=[]; traces=[]
    with threadpool_limits(limits=1):
        for si,shape in enumerate(gen.SHAPES):
            for ti,topology in enumerate(gen.TOPO):
                for rep in range(reps):
                    a,b=evaluate(shape,topology,rep,MASTER+si*10000+ti*1000+rep,sweeps); rows.extend(a); traces.extend(b)
                print(f'{shape} / {topology}: {reps} graphs complete',flush=True)
    expected=4*reps*len(gen.REGIMES)*len(METHODS); assert len(rows)==expected==len({(r['graph_id'],r['regime'],r['method']) for r in rows}); assert all(np.isfinite(r['macro_ari']) and np.isfinite(r['test_gain']) and r['delta_objective']>=-1e-10 for r in rows)
    gen.write_csv(out/'optimizer_results.csv',rows); gen.write_csv(out/'sweep_trace.csv',traces); pairs=[]
    for gid in sorted({r['graph_id'] for r in rows}):
        for reg in gen.REGIMES:
            q={r['method']:r for r in rows if r['graph_id']==gid and r['regime']==reg}; base=q['initialization']; u=q['uniform']
            for method in METHODS[1:]:
                x=q[method]; pairs.append(dict(graph_id=gid,regime=reg,selected=x['selected'],method=method,delta_ari=x['macro_ari']-base['macro_ari'],delta_test_gain=x['test_gain']-base['test_gain'],delta_objective=x['delta_objective'],delta_ari_vs_uniform=x['macro_ari']-u['macro_ari'],delta_objective_vs_uniform=x['objective_final']-u['objective_final'],evaluations=x['evaluations'],runtime_seconds=x['runtime_seconds']))
    gen.write_csv(out/'paired_results.csv',pairs); groups={}
    for method in METHODS[1:]:
        for reg in gen.REGIMES:
            q=[r for r in pairs if r['regime']==reg and r['method']==method]; d=np.array([r['delta_ari'] for r in q]); groups[f'{method}/{reg}']=dict(graphs=len(q),median_delta_ari=float(np.median(d)),improved=int(sum(d>1e-10)),worsened=int(sum(d< -1e-10)),**{'median_'+key:float(np.median([r[key] for r in q])) for key in ('delta_objective','delta_ari_vs_uniform','delta_objective_vs_uniform','delta_test_gain','evaluations','runtime_seconds')})
    result=dict(status='SMOKE_TEST_COMPLETE' if args.smoke_test else 'OPTIMIZER_PILOT_COMPLETE_REVIEW_REQUIRED',independent_graphs=4*reps,evaluations=len(rows),monotonicity='PASS',by_method_regime=groups,final_holdout_used=False,phase1_writes=0)
    (out/'step05b_summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8'); bundle=out/'Step05B_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p!=bundle:z.write(p,p.name)
    print('\n=== PHASE II / STEP 05B ===\nStatus:',result['status']); print('Independent graphs:',result['independent_graphs'],'| Method evaluations:',len(rows),'| Monotonicity: PASS')
    for k,q in groups.items(): print(f"  {k}: delta ARI={q['median_delta_ari']:.6f}; worse={q['worsened']}/{q['graphs']}; delta objective={q['median_delta_objective']:.6f}; vs uniform ARI={q['median_delta_ari_vs_uniform']:.6f}")
    print('Upload:',bundle,'\nDevelopment only. No final holdout or Phase1 writes.')
if __name__=='__main__':main()
