"""Post-hoc sparse gate failure localization. Reuses exposed Step06B graphs.
No fresh holdout, no test-edge scoring, no Phase1 access. Run from Phase2.
"""
import argparse, csv, hashlib, io, json, zipfile
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from scipy.sparse import hstack
from sklearn.metrics import adjusted_rand_score
from threadpoolctl import threadpool_limits
import P2_Step06B_Sparse_Bipartite_Stress_Test as old
import P2_Step05A_Signed_Initialization_Pilot as init
import P2_Step04B_Signed_Objective_Diagnostic as gen
ROOT=Path(__file__).resolve().parent.parent
PRIOR='f804a775fc71bfe996c23663274ce4213eff47391c4fef7e7b9a51854a3f6c25'
HASHES={ 'P2_Step06B_Sparse_Bipartite_Stress_Test.py':'814e62b36141870d10456fbc1b1a468b6e160f606196c12e2c481cdb64de5742', **old.HASHES }
VARIANTS={'original':('train',1.),'separate_calibration':('calibration',1.),'row_shrinkage':('train',.25),'calibration_and_shrinkage':('calibration',.25)}
CANDIDATES=('unsigned','residual_signed','joint_embedding','signed_difference','oracle')
POOLS={'original_pool':('residual_signed','joint_embedding'),'expanded_pool':('residual_signed','joint_embedding','signed_difference')}

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')
def evaluate(n,m,k,topology,rep,seed):
    init.K=k
    i,j,signs,ref=old.make_graph(n,m,k,topology,seed)
    order=np.random.default_rng(seed+1234567).permutation(len(i))
    a,b,c=(int(x*len(i)) for x in (.50,.65,.80))
    tr,va,cal=order[:a],order[a:b],order[b:c] # final 20% not accessed by fits or scores
    row,col=gen.onehot(i,n),gen.onehot(j,m)
    base=hstack([row,col],format='csr')
    T=np.zeros((n,m)); T[i[tr],j[tr]]=1
    dr,dc=T.sum(1),T.sum(0); U=init.embedding(T,dr,dc)
    unsigned=init.cluster(U,seed)
    gid=f'K{k}_{topology}_{rep:02d}'
    records=[]; gates=[]
    for reg,y in signs.items():
        null=init.fit(base,y,tr); p=null.predict_proba(base[tr])[:,1]
        P=np.zeros_like(T);P[i[tr],j[tr]]=y[tr];N=T-P
        R=np.zeros_like(T);R[i[tr],j[tr]]=y[tr]-p
        E=init.embedding(R,dr,dc)
        J=tuple(np.column_stack([init.normalize(u),init.normalize(e)]) for u,e in zip(U,E))
        parts={'unsigned':unsigned,'residual_signed':init.cluster(E,seed),'joint_embedding':init.cluster(J,seed),'signed_difference':init.cluster(init.embedding(P-N,dr,dc),seed),'oracle':ref}
        aris={name:float((adjusted_rand_score(ref[0],r)+adjusted_rand_score(ref[1],s))/2) for name,(r,s) in parts.items()}
        for variant,(fitset,scale) in VARIANTS.items():
            fitidx=tr if fitset=='train' else cal
            B=base if scale==1. else hstack([row*scale,col],format='csr')
            bn=init.fit(B,y,fitidx); nullval=init.loss(bn,B,y,va)
            gains={}
            for name,(r,s) in parts.items():
                X=hstack([B,gen.onehot(r[i]*k+s[j],k*k)],format='csr')
                model=init.fit(X,y,fitidx)
                trainloss=init.loss(model,X,y,fitidx)
                val=init.loss(model,X,y,va);gains[name]=nullval-val
                records.append(dict(graph_id=gid,k=k,topology=topology,regime=reg,variant=variant,method=name,macro_ari=aris[name],fit_gain=init.loss(bn,B,y,fitidx)-trainloss,validation_gain=gains[name],validation_loss=val,fit_edges=len(fitidx),validation_edges=len(va)))
            for pool,methods in POOLS.items():
                best=max(methods,key=lambda x:gains[x]); chosen=best if gains[best]>.01 and gains[best]-gains['unsigned']>.01 else 'unsigned'
                gates.append(dict(graph_id=gid,k=k,topology=topology,regime=reg,variant=variant,pool=pool,chosen=chosen,challenger=best,challenger_gain=gains[best],unsigned_gain=gains['unsigned'],oracle_gain=gains['oracle'],delta_ari=aris[chosen]-aris['unsigned'],chosen_ari=aris[chosen]))
    return records,gates

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--smoke-test',action='store_true');smoke=ap.parse_args().smoke_test
    for name,digest in HASHES.items():
        if sha(Path(__file__).parent/name)!=digest:raise SystemExit('Frozen dependency mismatch: '+name)
    prior=None; original={}
    if not smoke:
        paths=sorted((ROOT/'Results'/'Step06B_Sparse_Bipartite_Stress_Test').glob('*/Step06B_review_bundle.zip'))
        matches=[p for p in paths if sha(p)==PRIOR]
        if len(matches)!=1:raise SystemExit('Expected exactly one verified Step06B bundle')
        prior=matches[0]
        with zipfile.ZipFile(prior) as z:
            if z.testzip():raise SystemExit('Corrupt prior ZIP')
            s=json.loads(z.read('step06b_summary.json'))
            if s['stress_success'] or s['evaluations']!=1176:raise SystemExit('Unexpected Step06B summary')
            original={(r['graph_id'],r['regime'],r['method']):r for r in csv.DictReader(io.StringIO(z.read('method_results.csv').decode()))}
    out=ROOT/'Results'/('Step06C_Sparse_Gate_Diagnostic'+('_SMOKE' if smoke else ''))/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True)
    dump(out/'diagnostic_contract.json',dict(purpose='Post-hoc failure localization, not a new acceptance test',prior_sha256=PRIOR,script_sha256=sha(__file__),dependencies=HASHES,variants=VARIANTS,pools=POOLS,gate=.01,split='original 50% embedding training, 15% selection, 15% separate calibration, final 20% unused',limitations=['Same previously exposed synthetic graphs; planted labels only for ARI and oracle diagnostic, never candidate selection','Separate calibration uses fewer edges, so failure cannot rule out in-sample overfitting','Row feature scale 0.25 strengthens L2 shrinkage of row effects; one prespecified diagnostic, not tuned','K known, no biological validation','Do not reinterpret Step06B FAIL'],smoke=smoke))
    records=[];gates=[]
    with threadpool_limits(limits=1):
        for ki,k in enumerate((3,8) if not smoke else (3,)):
            for ti,topology in enumerate(('neutral','informative') if not smoke else ('neutral',)):
                for rep in range(6 if not smoke else 1):
                    r,g=evaluate(4467 if not smoke else 240,41,k,topology,rep,6202026+ki*10000+ti*1000+rep);records+=r;gates+=g
                    print(f'K={k} / {topology} / replicate {rep+1} complete',flush=True)
    n=1 if smoke else 24
    assert len(records)==n*7*4*5 and len(gates)==n*7*4*2
    assert len({(r['graph_id'],r['regime'],r['variant'],r['method']) for r in records})==len(records)
    assert all(np.isfinite(r['validation_gain']) for r in records)
    diffs=[]
    if not smoke:
        for r in records:
            if r['variant']=='original' and r['method']!='oracle':
                p=original[r['graph_id'],r['regime'],r['method']]
                diffs.append(abs(r['validation_gain']-float(p['validation_gain'])))
                diffs.append(abs(r['macro_ari']-float(p['macro_ari'])))
    replay=max(diffs,default=0.)
    gen.write_csv(out/'score_diagnostics.csv',records);gen.write_csv(out/'gate_diagnostics.csv',gates)
    summary=[]
    for v in VARIANTS:
        for pool in POOLS:
            for reg in old.REGIMES:
                q=[g for g in gates if (g['variant'],g['pool'],g['regime'])==(v,pool,reg)]
                summary.append(dict(variant=v,pool=pool,regime=reg,graphs=len(q),signed_selected=sum(g['chosen']!='unsigned' for g in q),median_delta_ari=float(np.median([g['delta_ari'] for g in q])),losses_gt_02=sum(g['delta_ari']<-.02 for g in q),median_challenger_gain=float(np.median([g['challenger_gain'] for g in q])),median_oracle_gain=float(np.median([g['oracle_gain'] for g in q]))))
    gen.write_csv(out/'regime_summary.csv',summary)
    combined=[]
    for v in VARIANTS:
        for pool in POOLS:
            q=[g for g in gates if g['variant']==v and g['pool']==pool and g['regime'] in old.PRIMARY]
            c=[g for g in gates if g['variant']==v and g['pool']==pool and g['regime'] in old.CONTROLS]
            combined.append(dict(variant=v,pool=pool,informative_selected=sum(g['chosen']!='unsigned' for g in q),informative_cases=len(q),median_case_delta_ari=float(np.median([g['delta_ari'] for g in q])),control_selected=sum(g['chosen']!='unsigned' for g in c),control_cases=len(c),control_losses_gt_02=sum(g['delta_ari']<-.02 for g in c)))
    status='SMOKE_TEST_COMPLETE' if smoke else ('DIAGNOSTIC_COMPLETE_REVIEW_REQUIRED' if replay<1e-7 else 'ORIGINAL_REPLAY_MISMATCH_REVIEW_REQUIRED')
    dump(out/'step06c_summary.json',dict(status=status,graphs=n,score_evaluations=len(records),gate_evaluations=len(gates),original_max_abs_difference=replay if not smoke else None,combined=combined,phase1_access=False,final_test_scoring=False,confirmatory_validation=False))
    bundle=out/'Step06C_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p!=bundle:z.write(p,p.name)
    print('\n=== PHASE II / STEP 06C ===\nStatus:',status,'\nOriginal replay max difference:',replay if not smoke else 'not checked')
    for q in combined:print(f"{q['variant']} / {q['pool']}: informative selected {q['informative_selected']}/{q['informative_cases']}; median delta ARI={q['median_case_delta_ari']:.6f}; controls selected {q['control_selected']}/{q['control_cases']}; control losses >.02={q['control_losses_gt_02']}")
    print('Upload:',bundle,'\nPost-hoc diagnosis only; Step06B FAIL remains unchanged.')
if __name__=='__main__':main()
