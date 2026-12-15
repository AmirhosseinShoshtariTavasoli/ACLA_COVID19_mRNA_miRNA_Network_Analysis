#!/usr/bin/env python3
"""Phase II Step 04A: synthetic development-only signed representation diagnostic."""
import csv, hashlib, json, platform, sys, zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score
from threadpoolctl import threadpool_limits
from importlib.metadata import version

PREVIOUS = 'Results/Step03D_Optimizer_Diagnostic/20261214T163806_832749Z/Step03D_review_bundle.zip'
PREVIOUS_SHA = '031f02542a451ad3eec0ea5169d5bcc1b81d3f5d42ac8ff39ad38836195e9278'
K = 3
REPS = 8
MASTER = 4102026
SHAPES = {'balanced': (120,120), 'imbalanced': (180,36)}
TOPOLOGY = {'neutral': (.20,.20), 'informative': (.32,.14)}
REGIMES = ('positive_within','negative_within','shuffled_positive_within','shuffled_negative_within')
VIEWS = ('unsigned','positive_only','negative_only','signed_difference','two_channel')

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x): p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')
def table(p,rows):
    with p.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def graph(n,m,pin,pout,rng):
    a=rng.permutation(np.arange(n)%K); b=rng.permutation(np.arange(m)%K)
    within=a[:,None]==b[None,:]
    du=np.clip(rng.lognormal(0,.45,n),.4,2.0); dv=np.clip(rng.lognormal(0,.45,m),.4,2.0)
    p=np.clip(np.where(within,pin,pout)*du[:,None]*dv[None,:],0,.9)
    mask=rng.random((n,m))<p
    return a,b,within,mask

def assign(mask,within,rng,positive_within):
    p=np.where(within,.85,.15) if positive_within else np.where(within,.15,.85)
    return np.where(mask,np.where(rng.random(mask.shape)<p,1,-1),0).astype(np.int8)

def shuffled(s,mask,rng):
    result=np.zeros_like(s); result[mask]=rng.permutation(s[mask]); return result

def views(s):
    pos=(s>0).astype(float); neg=(s<0).astype(float)
    return {'unsigned': (pos+neg,(pos+neg).T), 'positive_only':(pos,pos.T),
            'negative_only':(neg,neg.T), 'signed_difference':(s.astype(float),s.T.astype(float)),
            'two_channel':(np.concatenate((pos,neg),axis=1),np.concatenate((pos.T,neg.T),axis=1))}

def recover(x,truth,seed):
    # Same preprocessing/rank/clustering for every representation. Retain zero rows.
    norms=np.linalg.norm(x,axis=1,keepdims=True)
    x=np.divide(x,norms,out=np.zeros_like(x),where=norms>0)
    u,s,_=np.linalg.svd(x,full_matrices=False)
    emb=u[:,:K]*s[:K]
    pred=KMeans(n_clusters=K,n_init=20,random_state=seed,algorithm='lloyd').fit_predict(emb)
    return float(adjusted_rand_score(truth,pred)),len(set(pred)),int((norms[:,0]==0).sum())

def run(out):
    records=[]; graphs=[]
    with threadpool_limits(limits=1):
        for i,(shape,(n,m)) in enumerate(SHAPES.items()):
            for j,(top,(pin,pout)) in enumerate(TOPOLOGY.items()):
                for rep in range(REPS):
                    seed=MASTER+1000*i+100*j+rep
                    rng=np.random.default_rng(seed)
                    a,b,within,mask=graph(n,m,pin,pout,rng)
                    gid=f'{shape}_{top}_{rep:02d}'
                    if not mask.any(): raise RuntimeError('Empty graph')
                    s1=assign(mask,within,rng,True); s2=assign(mask,within,rng,False)
                    signed={'positive_within':s1,'negative_within':s2,
                        'shuffled_positive_within':shuffled(s1,mask,rng),
                        'shuffled_negative_within':shuffled(s2,mask,rng)}
                    for regime,s in signed.items():
                        assert np.array_equal(s!=0,mask)
                        if regime.startswith('shuffled_'):
                            assert (s>0).sum()==(signed[regime.removeprefix('shuffled_')]>0).sum()
                        graphs.append(dict(graph_id=gid,shape=shape,topology=top,replicate=rep,seed=seed,
                            regime=regime,n_left=n,n_right=m,edges=int(mask.sum()),positive=int((s>0).sum()),
                            negative=int((s<0).sum()),within_edges=int((mask&within).sum()),
                            positive_within=int(((s>0)&within).sum()),positive_between=int(((s>0)&~within).sum()),
                            isolated_left=int((mask.sum(1)==0).sum()),isolated_right=int((mask.sum(0)==0).sum()),
                            topology_sha256=hashlib.sha256(mask.tobytes()).hexdigest(),
                            sign_sha256=hashlib.sha256(s.tobytes()).hexdigest()))
                        for name,(left,right) in views(s).items():
                            al,kl,zl=recover(left,a,seed); ar,kr,zr=recover(right,b,seed)
                            records.append(dict(graph_id=gid,shape=shape,topology=top,replicate=rep,seed=seed,regime=regime,
                                representation=name,ari_left=al,ari_right=ar,ari_macro=(al+ar)/2,
                                clusters_left=kl,clusters_right=kr,zero_rows_left=zl,zero_rows_right=zr))
                print(f'{shape} / {top}: {REPS} independent topology draws complete',flush=True)
    lookup={(r['graph_id'],r['regime'],r['representation']):r for r in records}
    paired=[]
    for r in records:
        if r['representation']!='two_channel': continue
        gid,reg=r['graph_id'],r['regime']
        u=lookup[gid,reg,'unsigned']['ari_macro']; p=lookup[gid,reg,'positive_only']['ari_macro']; n=lookup[gid,reg,'negative_only']['ari_macro']; d=lookup[gid,reg,'signed_difference']['ari_macro']
        paired.append(dict(graph_id=gid,shape=r['shape'],topology=r['topology'],regime=reg,
                           ari_two_channel=r['ari_macro'],delta_unsigned=r['ari_macro']-u,
                           delta_positive_only=r['ari_macro']-p,delta_negative_only=r['ari_macro']-n,
                           delta_signed_difference=r['ari_macro']-d))
    groups=defaultdict(list)
    for r in paired: groups[r['shape'],r['topology'],r['regime']].append(r)
    summaries=[]
    for (shape,top,reg),rr in groups.items():
        z=dict(shape=shape,topology=top,regime=reg,independent_graphs=len(rr))
        for metric in ('ari_two_channel','delta_unsigned','delta_positive_only','delta_negative_only','delta_signed_difference'):
            a=np.array([r[metric] for r in rr]); z['median_'+metric]=float(np.median(a));z['mean_'+metric]=float(a.mean())
        summaries.append(z)
    expected=len(SHAPES)*len(TOPOLOGY)*REPS*len(REGIMES)*len(VIEWS)
    if len(records)!=expected or len(lookup)!=expected: raise RuntimeError('Incomplete/duplicate evaluations')
    # Exact invariance check: unsigned view must not depend on edge signs.
    for gid in {r['graph_id'] for r in records}:
        vals=[lookup[gid,reg,'unsigned']['ari_macro'] for reg in REGIMES]
        if max(vals)-min(vals)>1e-12: raise RuntimeError('Unsigned invariance failed')
    table(out/'graph_manifest.csv',graphs);table(out/'representation_results.csv',records)
    table(out/'paired_differences.csv',paired);table(out/'family_summary.csv',summaries)
    return dict(status='DEVELOPMENT_DIAGNOSTIC_COMPLETE_REVIEW_REQUIRED',independent_graphs=len(graphs)//len(REGIMES),
                graph_sign_instances=len(graphs),representation_evaluations=len(records),unsigned_invariance='PASS',
                evaluation_set_generated=False,real_network_used=False,acla_executed=False,phase1_writes=0)

def main():
    root=Path(__file__).resolve().parent.parent
    if root.name.lower()!='phase2': raise RuntimeError('Save script in phase2/Scripts')
    prior=root/PREVIOUS
    if sha(prior)!=PREVIOUS_SHA: raise RuntimeError('Step03D bundle differs from reviewed bytes')
    with zipfile.ZipFile(prior) as z:
        if z.testzip() is not None: raise RuntimeError('Step03D ZIP integrity error')
        s=json.loads(z.read('step03d_summary.json'))
        if not s['final_partition_match']: raise RuntimeError('Step03D replay mismatch')
    out=root/'Results'/'Step04A_Signed_Representation_Diagnostic'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    out.mkdir(parents=True,exist_ok=False)
    contract=dict(purpose='Exploratory development-only signal recovery; not an A-CLA benchmark or acceptance test',
        master_seed=MASTER,shapes=SHAPES,topology_probabilities=TOPOLOGY,replicates=REPS,communities=K,
        sign_regimes=REGIMES,representations=VIEWS,degree_heterogeneity='independent clipped lognormal propensities',
        sign_control='permute signs over existing edges, preserving count and topology',
        preprocessing='row L2 normalization, rank 3 SVD U*S, KMeans n_init=20; identical seed for all views',
        metric='ARI per modality and equal-weight macro ARI; graphs are independent units; no joint partition inference',
        interpretation='Synthetic sign signal is planted; success does not imply real-network sign informativeness. No thresholds, tuning or holdout claims.',
        previous_sha256=PREVIOUS_SHA,script_sha256=sha(Path(__file__)),versions={p:version(p) for p in ('numpy','scikit-learn','threadpoolctl')},python=platform.python_version())
    dump(out/'diagnostic_contract.json',contract)
    summary=run(out);dump(out/'step04a_summary.json',summary)
    bundle=out/'Step04A_review_bundle.zip'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p!=bundle:z.write(p,p.name)
    print('\n=== PHASE II / STEP 04A ===')
    print('Status:',summary['status']);print('Independent graphs:',summary['independent_graphs'],'| Representation evaluations:',summary['representation_evaluations'])
    print('Unsigned invariance:',summary['unsigned_invariance']);print('Upload:',bundle)
    print('Development diagnostic only. No A-CLA run or holdout evaluation.')
if __name__=='__main__':main()
