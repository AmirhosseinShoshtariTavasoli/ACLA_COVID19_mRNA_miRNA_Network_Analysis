"""Development-only optimizer safeguard. Run in phase2 with py -3.12.
Requires unchanged Step04B, Step05A, Step05B scripts and existing packages.
No Phase1 reads/writes. No final holdout. Known K=3.
"""
import argparse, hashlib, json, sys, zipfile
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from scipy.sparse import hstack
from sklearn.metrics import adjusted_rand_score
from threadpoolctl import threadpool_limits
import P2_Step04B_Signed_Objective_Diagnostic as gen
import P2_Step05A_Signed_Initialization_Pilot as init
import P2_Step05B_Adaptive_Optimizer_Pilot as opt

ROOT=Path(__file__).resolve().parent.parent
MASTER=5402026
K=init.K
GATE=0.01
OPTIMIZERS=('uniform','adaptive','greedy')
METHODS=('unsigned','gated_init',*OPTIMIZERS,*('guarded_'+m for m in OPTIMIZERS))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def evaluate(shape,topology,rep,seed,sweeps):
    n,m,i,j,_,_,signs,parts=gen.make_graph(shape,topology,seed)
    order=np.random.default_rng(seed+1234567).permutation(len(i))
    a,b,c=(int(x*len(i)) for x in (.50,.65,.80))
    tr,v1,v2,te=order[:a],order[a:b],order[b:c],order[c:]
    assert len(np.unique(np.concatenate((tr,v1,v2,te))))==len(i)
    base=hstack([gen.onehot(i,n),gen.onehot(j,m)],format='csr')
    T=np.zeros((n,m)); T[i[tr],j[tr]]=1
    dr,dc=T.sum(1),T.sum(0)
    U=init.embedding(T,dr,dc); unsigned=init.cluster(U,seed)
    rows=[]; traces=[]
    gid=f'{shape}_{topology}_{rep:02d}'
    for reg,y in signs.items():
        null=init.fit(base,y,tr); p=null.predict_proba(base[tr])[:,1]
        R=np.zeros_like(T); V=np.zeros_like(T)
        R[i[tr],j[tr]]=y[tr]-p; V[i[tr],j[tr]]=p*(1-p)
        E=init.embedding(R,dr,dc)
        J=tuple(np.column_stack([init.normalize(u),init.normalize(e)]) for u,e in zip(U,E))
        candidates={'unsigned':unsigned,'residual_signed':init.cluster(E,seed),'joint_embedding':init.cluster(J,seed)}
        def fit_partition(part):
            r,c=part
            X=hstack([base,gen.onehot(r[i]*K+c[j],K*K)],format='csr')
            return X,init.fit(X,y,tr)
        fitted={name:fit_partition(part) for name,part in candidates.items()}
        null_v1=init.loss(null,base,y,v1)
        gain={name:null_v1-init.loss(model,X,y,v1) for name,(X,model) in fitted.items()}
        challenger=max(('residual_signed','joint_embedding'),key=lambda name:gain[name])
        chosen=challenger if gain[challenger]>GATE and gain[challenger]-gain['unsigned']>GATE else 'unsigned'
        start=candidates[chosen]; X0,M0=fitted[chosen]; start_v2=init.loss(M0,X0,y,v2)
        # All optimizers run for diagnostic comparison, even if unsigned selected.
        # Guarded variants must retain unsigned fallback; only accept refinement
        # of a signed initializer if a separate validation split improves loss.
        results={'unsigned':(unsigned,*fitted['unsigned'],False,0,0,0.),
                 'gated_init':(start,X0,M0,False,0,0,0.)}
        for method in OPTIMIZERS:
            r,c,q0,q,acc,ev,vis,sec,trace=opt.optimize((T,R,V),*start,chosen!='unsigned',method,seed+7654321,sweeps)
            X,M=fit_partition((r,c)); v2_gain=start_v2-init.loss(M,X,y,v2)
            accept=chosen!='unsigned' and v2_gain>GATE
            results[method]=((r,c),X,M,False,acc,ev,sec)
            results['guarded_'+method]=((r,c),X,M,True,acc,ev,sec) if accept else (start,X0,M0,False,acc,ev,sec)
            traces.append(dict(graph_id=gid,regime=reg,method=method,selected_init=chosen,accepted_by_guard=accept,validation2_gain=v2_gain,objective_initial=q0,objective_final=q,accepted_moves=acc,evaluations=ev,runtime_seconds=sec))
        # No planted labels or test signs used for any method-selection decision.
        ref_r,ref_c=parts['planted']; null_te=init.loss(null,base,y,te)
        for method,(part,X,M,accepted,acc,ev,sec) in results.items():
            r,c=part; ar=adjusted_rand_score(ref_r,r); ac=adjusted_rand_score(ref_c,c)
            rows.append(dict(graph_id=gid,shape=shape,topology=topology,replicate=rep,seed=seed,regime=reg,method=method,selected_init=chosen,guard_accepted=accepted,train_edges=len(tr),init_validation_edges=len(v1),optimizer_validation_edges=len(v2),test_edges=len(te),ari_row=ar,ari_column=ac,macro_ari=(ar+ac)/2,test_gain=null_te-init.loss(M,X,y,te),validation2_gain=start_v2-init.loss(M,X,y,v2),evaluations=ev,runtime_seconds=sec))
    return rows,traces

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--smoke-test',action='store_true'); args=ap.parse_args()
    reps=1 if args.smoke_test else 8; sweeps=2 if args.smoke_test else opt.SWEEPS
    prior=sorted((ROOT/'Results'/'Step05B_Adaptive_Optimizer_Pilot').glob('*/Step05B_review_bundle.zip'))
    if not args.smoke_test:
        if not prior: raise SystemExit('Step05B review bundle missing')
        with zipfile.ZipFile(prior[-1]) as z:
            s=json.loads(z.read('step05b_summary.json')); c=json.loads(z.read('pilot_contract.json'))
            if z.testzip() or s['independent_graphs']!=16 or s['evaluations']!=320 or s['monotonicity']!='PASS': raise SystemExit('Step05B prerequisite failed')
            for key,mod in [('script_sha256',opt),('initialization_sha256',init),('generator_sha256',gen)]:
                if c[key]!=sha(Path(mod.__file__)): raise SystemExit('Dependency script hash mismatch: '+key)
    folder='Step05C_Optimizer_Validation_Gate'+('_SMOKE' if args.smoke_test else '')
    out=ROOT/'Results'/folder/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out.mkdir(parents=True)
    contract=dict(purpose='Final development diagnostic of optimizer safeguard; no final holdout',master_seed=MASTER,replicates=reps,shapes=gen.SHAPES,topology=gen.TOPO,regimes=gen.REGIMES,methods=METHODS,known_K=K,sweeps=sweeps,split='50/15/15/20 observed edges: training/initialization validation/optimizer validation/test',gate=GATE,rule='Initial signed selection uses unchanged Step05A rule on v1. Guarded optimizer accepted only for signed initializer and separate v2 logloss improvement >0.01. No test or labels used for decisions.',limitations=['Known K and same generator family; not confirmatory','Test edges share vertices','Control fallback is by design when unsigned selected','Sign prediction is not a guarantee of community recovery','Greedy evaluates more proposals; costs recorded','Guard changes effective training fraction relative to Step05B'],script_sha256=sha(Path(__file__)),optimizer_sha256=sha(Path(opt.__file__)),initialization_sha256=sha(Path(init.__file__)),generator_sha256=sha(Path(gen.__file__)),previous_sha256=sha(prior[-1]) if prior else None,python=sys.version.split()[0],numpy=np.__version__)
    (out/'pilot_contract.json').write_text(json.dumps(contract,indent=2),encoding='utf-8')
    rows=[]; traces=[]
    with threadpool_limits(limits=1):
        for si,shape in enumerate(gen.SHAPES):
            for ti,topology in enumerate(gen.TOPO):
                for rep in range(reps):
                    a,b=evaluate(shape,topology,rep,MASTER+si*10000+ti*1000+rep,sweeps); rows.extend(a); traces.extend(b)
                print(f'{shape} / {topology}: {reps} graphs complete',flush=True)
    expected=4*reps*len(gen.REGIMES)*len(METHODS)
    assert len(rows)==expected==len({(r['graph_id'],r['regime'],r['method']) for r in rows})
    assert len(traces)==4*reps*len(gen.REGIMES)*len(OPTIMIZERS)
    assert all(np.isfinite(r['macro_ari']) and np.isfinite(r['test_gain']) for r in rows)
    assert all(r['objective_final']>=r['objective_initial']-1e-10 for r in traces)
    gen.write_csv(out/'method_results.csv',rows); gen.write_csv(out/'optimizer_gate_trace.csv',traces)
    pairs=[]
    for gid in sorted({r['graph_id'] for r in rows}):
        for reg in gen.REGIMES:
            q={r['method']:r for r in rows if r['graph_id']==gid and r['regime']==reg}
            base=q['gated_init']; u=q['unsigned']
            for method in METHODS[1:]:
                x=q[method]; control=q['guarded_uniform'] if method.startswith('guarded_') else q['uniform']
                if method.startswith('guarded_') and not x['guard_accepted']:
                    assert abs(x['macro_ari']-base['macro_ari'])<1e-12 and abs(x['test_gain']-base['test_gain'])<1e-12
                pairs.append(dict(graph_id=gid,regime=reg,method=method,selected_init=x['selected_init'],guard_accepted=x['guard_accepted'],delta_ari=x['macro_ari']-base['macro_ari'],delta_ari_vs_unsigned=x['macro_ari']-u['macro_ari'],delta_ari_vs_uniform=x['macro_ari']-control['macro_ari'],delta_test_gain=x['test_gain']-base['test_gain'],evaluations=x['evaluations'],runtime_seconds=x['runtime_seconds']))
    gen.write_csv(out/'paired_results.csv',pairs)
    groups={}
    for method in METHODS[1:]:
        for reg in gen.REGIMES:
            q=[r for r in pairs if r['regime']==reg and r['method']==method]; d=np.array([r['delta_ari'] for r in q]); v=np.array([r['delta_ari_vs_uniform'] for r in q]);
            groups[f'{method}/{reg}']=dict(graphs=len(q),signed_init=sum(r['selected_init']!='unsigned' for r in q),guard_accepted=sum(r['guard_accepted'] for r in q),median_delta_ari=float(np.median(d)),improved=int(sum(d>1e-10)),worsened=int(sum(d< -1e-10)),median_delta_vs_uniform=float(np.median(v)),wins_vs_uniform=int(sum(v>1e-10)),losses_vs_uniform=int(sum(v< -1e-10)),**{'median_'+k:float(np.median([r[k] for r in q])) for k in ('delta_ari_vs_unsigned','delta_test_gain','evaluations','runtime_seconds')})
    result=dict(status='SMOKE_TEST_COMPLETE' if args.smoke_test else 'OPTIMIZER_GATE_DIAGNOSTIC_COMPLETE_REVIEW_REQUIRED',independent_graphs=4*reps,evaluations=len(rows),optimizer_evaluations=len(traces),monotonicity='PASS',fallback_consistency='PASS',by_method_regime=groups,final_holdout_used=False,phase1_writes=0)
    (out/'step05c_summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8'); bundle=out/'Step05C_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p!=bundle:z.write(p,p.name)
    print('\n=== PHASE II / STEP 05C ===\nStatus:',result['status']); print('Independent graphs:',result['independent_graphs'],'| Method evaluations:',len(rows),'| Monotonicity/fallback: PASS')
    for k,q in groups.items():
        if k.startswith('guarded_'): print(f"  {k}: accepted={q['guard_accepted']}/{q['graphs']}; delta ARI={q['median_delta_ari']:.6f}; worse={q['worsened']}; vs uniform={q['median_delta_vs_uniform']:.6f}")
    print('Upload:',bundle,'\nDevelopment only. No final holdout or Phase1 writes.')
if __name__=='__main__':main()
