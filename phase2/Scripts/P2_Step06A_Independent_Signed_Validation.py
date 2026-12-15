"""Frozen synthetic validation of signed bipartite initialization, not external biological validation.
Run from phase2 using py -3.12 Scripts/P2_Step06A_Independent_Signed_Validation.py.
No Phase1 reads/writes. Smoke mode uses disjoint seeds and separate outputs.
"""
import argparse, hashlib, json, sys, time, zipfile
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import scipy, sklearn
from scipy.special import expit
from scipy.sparse import hstack
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score
from threadpoolctl import threadpool_limits
import P2_Step04B_Signed_Objective_Diagnostic as gen
import P2_Step05A_Signed_Initialization_Pilot as init
import P2_Step05B_Adaptive_Optimizer_Pilot as opt
import P2_Step05C_Optimizer_Validation_Gate as guard

ROOT=Path(__file__).resolve().parent.parent
K=3; MASTER=6102026; SMOKE_MASTER=6192026; REPS=16; GATE=.01
SHAPES={'balanced':(150,120),'imbalanced':(240,36)}
TOPO={'neutral':(.18,.18),'informative':(.30,.12)}
REGIMES=('positive_within','negative_within','heterogeneous_blocks','weak_positive','shuffled_positive','shuffled_negative','node_propensity_only')
PRIMARY=('positive_within','negative_within','heterogeneous_blocks')
CONTROLS=('shuffled_positive','shuffled_negative','node_propensity_only')
METHODS=('unsigned','positive_only','negative_only','signed_difference','residual_signed','joint_embedding','gated_init','guarded_uniform','guarded_adaptive')
HASHES={'generator_sha256':(gen,'da46a5206460a95b231e3b576f1bff4bff5e98292f7cb39a602823d0f9654276'),'initialization_sha256':(init,'a36ded10d0bc70dcc81e01def148832c2441630d50b10be154361b91b2e6bc78'),'optimizer_sha256':(opt,'723cdbe2e1af4d1e3657654f317e781b9eeb0532fa778ae7aae8f23f22587154'),'script_sha256':(guard,'66b1f955c41ebd1618dcbe4fb429a77a20de73927a4156bb1f1a805965474f1d')}

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def make_graph(shape,topology,seed):
    rng=np.random.default_rng(seed); n,m=SHAPES[shape]; pin,pout=TOPO[topology]
    def labels(size):
        a=np.repeat(np.arange(K),[int(.50*size),int(.30*size),size-int(.50*size)-int(.30*size)])
        return rng.permutation(a)
    a,b=labels(n),labels(m)
    # Unequal community sizes, stronger degree variation, new sizes and topology density.
    dr=np.clip(rng.lognormal(0,.55,n),.35,2.4); dc=np.clip(rng.lognormal(0,.55,m),.35,2.4)
    prob=np.clip(np.where(a[:,None]==b[None,:],pin,pout)*dr[:,None]*dc[None,:],0,.90)
    i,j=np.nonzero(rng.random((n,m))<prob)
    nuisance=rng.normal(0,1.10,n)[i]+rng.normal(0,1.10,m)[j]
    block=np.where(a[i]==b[j],1.7,-1.7)
    hetero=np.array([[1.9,-1.4,-.7],[.8,-1.9,.9],[-1.2,.7,1.7]])[a[i],b[j]]
    def draw(s): return (rng.random(len(i))<expit(nuisance+s)).astype(int)
    pos=draw(block); neg=draw(-block)
    signs=dict(positive_within=pos,negative_within=neg,heterogeneous_blocks=draw(hetero),weak_positive=draw(.35*block),shuffled_positive=rng.permutation(pos),shuffled_negative=rng.permutation(neg),node_propensity_only=draw(0))
    return n,m,i,j,signs,(a,b)

def evaluate(shape,topology,rep,seed,sweeps):
    n,m,i,j,signs,ref=make_graph(shape,topology,seed)
    order=np.random.default_rng(seed+1234567).permutation(len(i)); a,b,c=(int(x*len(i)) for x in (.50,.65,.80)); tr,v1,v2,te=order[:a],order[a:b],order[b:c],order[c:]
    assert len(np.unique(np.concatenate([tr,v1,v2,te])))==len(i)
    base=hstack([gen.onehot(i,n),gen.onehot(j,m)],format='csr')
    T=np.zeros((n,m)); T[i[tr],j[tr]]=1; dr,dc=T.sum(1),T.sum(0)
    U=init.embedding(T,dr,dc); unsigned=init.cluster(U,seed)
    rows=[]; gid=f'{shape}_{topology}_{rep:02d}'
    for regime,y in signs.items():
        null=init.fit(base,y,tr); p=null.predict_proba(base[tr])[:,1]
        P=np.zeros_like(T); P[i[tr],j[tr]]=y[tr]; N=T-P
        R=np.zeros_like(T); V=np.zeros_like(T); R[i[tr],j[tr]]=y[tr]-p; V[i[tr],j[tr]]=p*(1-p)
        E=init.embedding(R,dr,dc); J=tuple(np.column_stack([init.normalize(u),init.normalize(e)]) for u,e in zip(U,E))
        parts={'unsigned':unsigned,'positive_only':init.cluster(init.embedding(P,dr,dc),seed),'negative_only':init.cluster(init.embedding(N,dr,dc),seed),'signed_difference':init.cluster(init.embedding(P-N,dr,dc),seed),'residual_signed':init.cluster(E,seed),'joint_embedding':init.cluster(J,seed)}
        def fit_partition(part):
            r,c=part; X=hstack([base,gen.onehot(r[i]*K+c[j],K*K)],format='csr'); return X,init.fit(X,y,tr)
        fits={name:fit_partition(part) for name,part in parts.items()}; null_v1=init.loss(null,base,y,v1)
        gains={name:null_v1-init.loss(model,X,y,v1) for name,(X,model) in fits.items()}
        challenger=max(('residual_signed','joint_embedding'),key=lambda name:gains[name]); chosen=challenger if gains[challenger]>GATE and gains[challenger]-gains['unsigned']>GATE else 'unsigned'
        start=parts[chosen]; X0,M0=fits[chosen]; v2_start=init.loss(M0,X0,y,v2)
        results={name:(part,*fits[name],False,0,0.,0.,0.) for name,part in parts.items()}
        results['gated_init']=(start,X0,M0,False,0,0.,0.,0.)
        for method in ('uniform','adaptive'):
            if chosen=='unsigned':
                results['guarded_'+method]=(start,X0,M0,False,0,0.,0.,0.); continue
            r,c,q0,q,acc,ev,vis,sec,_=opt.optimize((T,R,V),*start,True,method,seed+7654321,sweeps)
            if q<q0-1e-10: raise RuntimeError('Monotonicity failure')
            X,M=fit_partition((r,c)); gain=v2_start-init.loss(M,X,y,v2); accepted=gain>GATE
            results['guarded_'+method]=((r,c),X,M,True,ev,sec,q-q0,gain) if accepted else (start,X0,M0,False,ev,sec,q-q0,gain)
        # Planted labels and held-out test edges enter evaluation only, never selection.
        null_test=init.loss(null,base,y,te)
        for method in METHODS:
            (r,c),X,M,accepted,ev,sec,dq,vg=results[method]
            ar,ac=adjusted_rand_score(ref[0],r),adjusted_rand_score(ref[1],c)
            nr,nc=normalized_mutual_info_score(ref[0],r),normalized_mutual_info_score(ref[1],c)
            rows.append(dict(graph_id=gid,shape=shape,topology=topology,replicate=rep,seed=seed,regime=regime,method=method,selected_init=chosen,guard_accepted=accepted,edges=len(i),train_edges=len(tr),validation1_edges=len(v1),validation2_edges=len(v2),test_edges=len(te),isolated_train_rows=int(sum(dr==0)),isolated_train_columns=int(sum(dc==0)),ari_row=ar,ari_column=ac,macro_ari=(ar+ac)/2,macro_nmi=(nr+nc)/2,test_gain=null_test-init.loss(M,X,y,te),optimizer_evaluations=ev,optimizer_seconds=sec,optimizer_delta_objective=dq,validation2_gain=vg))
    return rows

def summarize(rows,smoke):
    by={(r['graph_id'],r['regime'],r['method']):r for r in rows}
    ids=sorted({r['graph_id'] for r in rows}); strata=[np.array([k for k,g in enumerate(ids) if g.startswith(f'{s}_{t}_')]) for s in SHAPES for t in TOPO]
    pairs=[]
    for g in ids:
        for regime in REGIMES:
            u=by[g,regime,'unsigned']; p=by[g,regime,'gated_init']; a=by[g,regime,'guarded_adaptive']; b=by[g,regime,'guarded_uniform']
            for method in METHODS[1:]:
                x=by[g,regime,method]
                pairs.append(dict(graph_id=g,regime=regime,method=method,delta_ari_vs_unsigned=x['macro_ari']-u['macro_ari'],delta_ari_vs_gated=x['macro_ari']-p['macro_ari'],delta_ari_vs_uniform=x['macro_ari']-b['macro_ari'],delta_test_gain_vs_unsigned=x['test_gain']-u['test_gain']))
    # Average within each independent graph before inference; no pseudoreplication of sign regimes.
    rng=np.random.default_rng(6107777 if not smoke else 6197777)
    ix=np.concatenate([rng.choice(s,size=(4000,len(s)),replace=True) for s in strata],axis=1)
    def contrast(method,baseline,regimes):
        vals=np.array([[by[g,r,method]['macro_ari']-by[g,r,baseline]['macro_ari'] for r in regimes] for g in ids]); d=vals.mean(axis=1)
        med=float(np.median(d)); ci=np.quantile(np.median(d[ix],axis=1),[.025,.975])
        return dict(graphs=len(ids),regimes=list(regimes),median_graph_mean_delta=med,mean_graph_mean_delta=float(d.mean()),bootstrap_95_CI=[float(x) for x in ci],case_fraction_worse_by_0_02=float(np.mean(vals<-.02)),case_fraction_better_by_0_02=float(np.mean(vals>.02)))
    stats={}
    for baseline in ('unsigned','positive_only','negative_only','signed_difference'):
        stats['gated_vs_'+baseline]=contrast('gated_init',baseline,PRIMARY)
    stats['gated_control_vs_unsigned']=contrast('gated_init','unsigned',CONTROLS)
    stats['adaptive_vs_uniform']=contrast('guarded_adaptive','guarded_uniform',PRIMARY)
    stats['adaptive_vs_gated']=contrast('guarded_adaptive','gated_init',PRIMARY)
    stats['adaptive_control_vs_unsigned']=contrast('guarded_adaptive','unsigned',CONTROLS)
    def superiority(s): return s['median_graph_mean_delta']>=.02 and s['bootstrap_95_CI'][0]>0
    def noninferiority(s): return s['bootstrap_95_CI'][0]>-.02 and s['case_fraction_worse_by_0_02']<=.10
    gates={'signed_vs_unsigned':superiority(stats['gated_vs_unsigned']),'signed_vs_positive_only':superiority(stats['gated_vs_positive_only']),'signed_control_noninferiority':noninferiority(stats['gated_control_vs_unsigned']),'adaptive_vs_uniform':superiority(stats['adaptive_vs_uniform']),'adaptive_vs_gated':superiority(stats['adaptive_vs_gated']),'adaptive_control_noninferiority':noninferiority(stats['adaptive_control_vs_unsigned'])}
    details=[]
    for regime in REGIMES:
        for method in METHODS:
            q=[by[g,regime,method] for g in ids]; d=np.array([x['macro_ari']-by[x['graph_id'],regime,'unsigned']['macro_ari'] for x in q]); details.append(dict(regime=regime,method=method,graphs=len(q),median_ari=float(np.median([x['macro_ari'] for x in q])),median_delta_ari_vs_unsigned=float(np.median(d)),worse=int(sum(d< -1e-10)),median_test_gain=float(np.median([x['test_gain'] for x in q])),signed_selected=sum(x['selected_init']!='unsigned' for x in q),guard_accepted=sum(x['guard_accepted'] for x in q)))
    return pairs,stats,gates,details

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--smoke-test',action='store_true'); args=ap.parse_args(); smoke=args.smoke_test
    reps=1 if smoke else REPS; sweeps=2 if smoke else opt.SWEEPS; master=SMOKE_MASTER if smoke else MASTER
    prior=sorted((ROOT/'Results'/'Step05C_Optimizer_Validation_Gate').glob('*/Step05C_review_bundle.zip'))
    for key,(mod,digest) in HASHES.items():
        if sha(mod.__file__)!=digest: raise SystemExit('Frozen dependency mismatch: '+key)
    if not smoke:
        if not prior: raise SystemExit('Step05C review bundle missing')
        with zipfile.ZipFile(prior[-1]) as z:
            s=json.loads(z.read('step05c_summary.json')); c=json.loads(z.read('pilot_contract.json'))
            if z.testzip() or s['evaluations']!=1280 or s['monotonicity']!='PASS' or s['fallback_consistency']!='PASS' or any(c[k]!=v[1] for k,v in HASHES.items()): raise SystemExit('Step05C prerequisite failed')
    root=ROOT/'Results'/('Step06A_Independent_Signed_Validation'+('_SMOKE' if smoke else ''))
    if not smoke and list(root.glob('*/frozen_contract.json')): raise SystemExit('A full validation was already initiated; preserve existing results and review before any rerun.')
    out=root/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'); out.mkdir(parents=True,exist_ok=False)
    contract=dict(purpose='Frozen independent synthetic validation of gated signed initialization; guarded optimizer is secondary',smoke=smoke,master_seed=master,replicates=reps,shapes=SHAPES,topology=TOPO,regimes=REGIMES,primary_regimes=PRIMARY,controls=CONTROLS,methods=METHODS,known_K=K,sweeps=sweeps,split='50/15/15/20 observed edges; training, initializer selection, optimizer gate, test',sign_gate=GATE,primary_candidate='gated_init',optimizer_secondary='guarded_adaptive versus guarded_uniform and gated_init',superiority='Median across independent graph-level mean paired ARI differences >= .02 and stratified graph bootstrap 95% lower bound > 0',control_noninferiority='95% lower bound > -.02 and fraction of control cases with paired ARI loss > .02 <= .10',acceptance='Signed success requires superiority to unsigned and positive-only plus control noninferiority; adaptive success additionally requires superiority to guarded uniform and gated initializer plus control noninferiority. Negative-only and signed-difference comparisons reported separately; weak signal exploratory. No retrospective alteration of R1 gates.',bootstrap='4000 stratified graph-level bootstrap replicates; percentile intervals; seed fixed; descriptive intervals, not multiplicity-adjusted',limitations=['Known K=3; unequal groups and new seeds/settings but related synthetic generator family','Shared vertices across edge splits; no independent biological validation','No sign labels or planted labels used for selection beyond training/validation observed signs','No original A-CLA or external state-of-the-art method comparison here','No claim that adaptive learning is useful unless secondary gates pass','No tuning on validation outcomes; any changed method requires fresh test design'],script_sha256=sha(__file__),dependencies={k:v[1] for k,v in HASHES.items()},previous_sha256=sha(prior[-1]) if prior else None,versions={'python':sys.version.split()[0],'numpy':np.__version__,'scipy':scipy.__version__,'sklearn':sklearn.__version__})
    (out/'frozen_contract.json').write_text(json.dumps(contract,indent=2),encoding='utf-8')
    rows=[]
    with threadpool_limits(limits=1):
        for si,shape in enumerate(SHAPES):
            for ti,topology in enumerate(TOPO):
                for rep in range(reps): rows.extend(evaluate(shape,topology,rep,master+si*10000+ti*1000+rep,sweeps))
                print(f'{shape} / {topology}: {reps} graphs complete',flush=True)
    expected=4*reps*len(REGIMES)*len(METHODS)
    assert len(rows)==expected==len({(r['graph_id'],r['regime'],r['method']) for r in rows})
    assert all(np.isfinite(r['macro_ari']) and np.isfinite(r['test_gain']) and r['optimizer_delta_objective']>=-1e-10 for r in rows)
    pairs,stats,gates,details=summarize(rows,smoke)
    gen.write_csv(out/'method_results.csv',rows); gen.write_csv(out/'paired_results.csv',pairs); gen.write_csv(out/'regime_summary.csv',details)
    result=dict(status='SMOKE_TEST_COMPLETE' if smoke else 'FROZEN_SYNTHETIC_VALIDATION_COMPLETE_REVIEW_REQUIRED',independent_graphs=4*reps,evaluations=len(rows),gates=gates,contrasts=stats,signed_success=all(gates[k] for k in ('signed_vs_unsigned','signed_vs_positive_only','signed_control_noninferiority')),adaptive_success=all(gates[k] for k in ('adaptive_vs_uniform','adaptive_vs_gated','adaptive_control_noninferiority')),smoke=smoke,phase1_writes=0)
    (out/'step06a_summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8'); bundle=out/'Step06A_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p!=bundle:z.write(p,p.name)
    print('\n=== PHASE II / STEP 06A ===\nStatus:',result['status']); print('Independent graphs:',result['independent_graphs'],'| Evaluations:',len(rows))
    for name,value in gates.items():print(f'  {name}: {"PASS" if value else "FAIL"}')
    for name,s in stats.items():print(f'  {name}: median delta ARI={s["median_graph_mean_delta"]:.6f}; CI={s["bootstrap_95_CI"]}')
    print('Upload:',bundle,'\nSynthetic validation only; no Phase1 writes.')

if __name__=='__main__':main()
