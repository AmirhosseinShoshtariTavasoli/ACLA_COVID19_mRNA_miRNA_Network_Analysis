import os
for k in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS"):
    os.environ[k]="1"
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, zipfile, io, traceback, platform
import numpy as np
import pandas as pd
import scipy
from scipy.stats import rankdata

ROOT=Path(__file__).resolve().parents[1]
SOURCES={
"11D":("Step11D_External_Filtering_Normalization","20261214T202209_893948Z","7b6c3f0e455681174a86ed1439efe4f9337cc1b5982958a31307a623ab83e77f"),
"12A":("Step12A_External_Association_Replication","20261214T202656_903057Z","30b97792e18cfdc28b5f56cc7e44428abd64e9746968b6b353530b31e6b84944")}

SOURCES["13A"]=("Step13A_Frozen_Community_Replication","20261214T203428_688583Z","adc0278927a68c35673b0e490ebcee47fa3d9f4e2d61b3314d128bd2af47a69a")
SOURCES["13B"]=("Step13B_Module_Replication_Null","20261214T203751_035307Z","d8de03ce76c88b8b71c39e796d8ef29fd8f67e1ff456a47f68fd22913be6a2f4")
POLICY={
 "timing":"Exploratory clinical analysis specified after association and module replication. Same external cohort; no independent clinical validation.",
 "family":"All 38 discovery-frozen modules, regardless of earlier replication significance. Primary 96 subjects; low-depth sensitivity 81 subjects, same primary edge family minus three ineligible edges.",
 "score":"For each module, average within each miRNA the discovery-sign-aligned product of covariate-residualized expression ranks (unit L2 norm multiplied by sqrt(n)); average equally across miRNAs. Cohort mean equals module macro aligned rho. No external edge significance filtering.",
 "model":"OLS score ~ intercept + sex + standardized log10 mRNA depth + standardized log10 miRNA depth + ICU. Two-sided approximate HC3 t tests; Holm across all 38 modules separately per cohort. Coefficient is an adjusted mean score difference, not a correlation coefficient or a prediction metric.",
 "limitations":["Scores use cohort-wide ranks and estimated nuisance effects; HC3 is approximate and does not fully propagate score-construction uncertainty.","ICU status is observational; possible severity, treatment and cell-composition confounding. Only three female ICU subjects overall and one in depth sensitivity.","No prognostic, causal, disease-specific or clinical utility claims; no Phase1 access."]}
def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def dump(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding="utf-8")
def source(k):
    stage,run,digest=SOURCES[k]
    p=ROOT/"Results"/stage/run/f"Step{k}_review_bundle.zip"
    require(sha(p)==digest,"Bundle hash mismatch: "+k)
    z=zipfile.ZipFile(p);require(z.testzip() is None,"ZIP CRC failure")
    return p,z
def csvz(z,n):return pd.read_csv(io.BytesIO(z.read(n)),dtype=str,keep_default_na=False)
def check_manifest(z,name):
    m=csvz(z,name).set_index("file");require(m.index.is_unique,"Duplicate manifest")
    for n,r in m.iterrows():
        if n in z.namelist():
            b=z.read(n);require(len(b)==int(r["bytes"]) and hashlib.sha256(b).hexdigest()==r.sha256,"Manifest mismatch "+n)
    return m
def matrix(base,m,kind,subjects,ids,selected):
    name=f"{kind}_primary_log2cpm.csv.gz";p=base/name;r=m.loc[name]
    require(p.stat().st_size==int(r["bytes"]) and sha(p)==r.sha256,"Matrix hash mismatch "+name)
    f=pd.read_csv(p,dtype={"discovery_id":str},keep_default_na=False)
    require(f.columns.tolist()==["discovery_id"]+subjects,"Sample alignment mismatch "+name)
    require(f.discovery_id.is_unique and set(f.discovery_id)==set(ids),"Feature alignment mismatch "+name)
    x=f.set_index("discovery_id").loc[selected,subjects].to_numpy(float)
    require(np.isfinite(x).all() and (x>=0).all(),"Invalid normalized expression")
    return x
def design(sm):
    sex=sm.sex_male.to_numpy(int)
    cols=[np.ones(len(sm)),sex]
    for k in ["mrna","mirna"]:
        v=np.log10(sm[k+"_library_total"].to_numpy(float))
        require(np.isfinite(v).all() and v.std()>0,"Invalid depth")
        cols.append((v-v.mean())/v.std())
    x=np.column_stack(cols);require(np.linalg.matrix_rank(x)==4,"Rank-deficient design")
    return np.linalg.qr(x,mode="reduced")[0],sex
def project(x,q):return x-(x@q)@q.T
def unit(x):
    norm=np.linalg.norm(x,axis=1)
    require(np.isfinite(norm).all() and (norm>1e-8).all(),"Zero/nonfinite residual norm")
    return x/norm[:,None]
def residuals(x,q):return project(rankdata(x,axis=1,method="average"),q)

def holm(p):
    p=np.asarray(p,float); order=np.argsort(p,kind="stable")
    adj=np.empty_like(p)
    adj[order]=np.minimum(1,np.maximum.accumulate(p[order]*(len(p)-np.arange(len(p)))))
    return adj


from scipy.stats import t as t_dist
KEY=["mRNA_id","miRNA_id"]
def hc3(y,sm):
    n=len(sm); q,sex=design(sm)
    icu=sm.icu.to_numpy(float)
    require(set(icu)=={0.,1.},"Missing ICU group")
    # QR nuisance columns span exactly the covariate space; scaling has no effect on ICU coefficient.
    X=np.column_stack([q,icu]); k=X.shape[1]
    require(np.linalg.matrix_rank(X)==k,"Clinical design rank deficient")
    inv=np.linalg.inv(X.T@X); H= X@inv
    h=np.sum(H*X,axis=1);require(np.max(h)<1-1e-10,"Unit leverage")
    coef=H.T@y; res=y-X@coef
    se=np.sqrt(np.sum((H[:,-1,None]*res/(1-h[:,None]))**2,axis=0))
    beta=coef[-1]; valid=np.isfinite(se)&(se>1e-12)&np.isfinite(beta)
    p=np.ones(y.shape[1]);p[valid]=2*t_dist.sf(abs(beta[valid]/se[valid]),n-k)
    crit=t_dist.ppf(.975,n-k)
    return beta,se,p,crit,valid,float(h.max())

def scores(e,mem,mods,genes,mirs,a,b):
    ii=e.mRNA_id.map({g:i for i,g in enumerate(genes)}).to_numpy(int)
    jj=e.miRNA_id.map({g:i for i,g in enumerate(mirs)}).to_numpy(int)
    sg=np.sign(e.full_rho.to_numpy(float));require((abs(sg)==1).all(),"Invalid discovery sign")
    result=[];records=[];n=a.shape[1]
    for r in mods.itertuples(index=False):
        m=mem[mem.method==r.method]; require(len(m)==4508 and m.node.is_unique,"Partition mismatch")
        part=m.set_index("node").community
        left=e.mRNA_id.map(part);right=e.miRNA_id.map(part)
        require(left.notna().all() and right.notna().all(),"Missing membership")
        ix=np.flatnonzero((left==r.community)&(right==r.community)); js=np.unique(jj[ix]); ys=[]
        for j in js:
            sub=ix[jj[ix]==j]
            ys.append(n*(a[ii[sub]]*sg[sub,None]).mean(axis=0)*b[j])
        result.append(np.mean(ys,axis=0) if len(ys) else np.zeros(n))
        records.append(dict(method=r.method,run=r.run,community=r.community,eligible_edges=len(ix),tested_mirnas=len(js),small_module=bool(len(ix)<20 or len(js)<2)))
    return np.column_stack(result),records

def analyze(sm,e,elig,mem,mods,genes,mirs,mats,tests,out):
    rows=[];sample_scores=[];summ={};primary_replay=None
    sig=tests.assign(sig=tests.positive_signal_holm.str.lower().eq("true")).groupby(["method","community"]).sig.all()
    require(len(sig)==38 and sig.sum()==12,"Module null result mismatch")
    for name in ["primary","depth_sensitivity"]:
        use=np.ones(len(sm),bool) if name=="primary" else sm.sensitivity_include.eq("1").to_numpy()
        sample=sm.loc[use].reset_index(drop=True);n=len(sample)
        ed=e if name=="primary" else e.merge(elig.loc[elig.sensitivity_eligible.eq("1"),KEY],on=KEY,validate="one_to_one")
        require(n==(96 if name=="primary" else 81) and len(ed)==(8968 if name=="primary" else 8965),"Cohort/edge count mismatch")
        # Only eligible nodes enter sensitivity residualization, avoiding removed constant features.
        g=sorted(ed.mRNA_id.unique());mi=sorted(ed.miRNA_id.unique())
        ai=[genes.index(x) for x in g];bi=[mirs.index(x) for x in mi]
        q,_=design(sample);a=unit(residuals(mats[0][ai][:,use],q));b=unit(residuals(mats[1][bi][:,use],q))
        y,recs=scores(ed,mem,mods,g,mi,a,b)
        if name=="primary":
            target=mods.macro_mean_aligned_rho.to_numpy(float);primary_replay=float(np.max(abs(y.mean(axis=0)-target)))
            require(primary_replay<1e-9 and all(r["eligible_edges"]==int(t.estimable_edges) and r["tested_mirnas"]==int(t.distinct_tested_mirna) for r,t in zip(recs,mods.itertuples())),"Module score replay mismatch")
        beta,se,p,crit,valid,leverage=hc3(y,sample);valid &= np.array([r["tested_mirnas"]>0 for r in recs]);p[~valid]=1.;adj=holm(p)
        icu=sample.icu.eq("1").to_numpy(); significant=valid&(adj<=.05)
        for i,r in enumerate(recs):
            r.update(model=name,n=n,n_icu=int(icu.sum()),n_non_icu=int((~icu).sum()),prior_both_null_significant=bool(sig.loc[(r["method"],r["community"])]),estimable=bool(valid[i]),score_mean=float(y[:,i].mean()) if r["tested_mirnas"] else None,
             icu_mean=float(y[icu,i].mean()) if r["tested_mirnas"] else None,non_icu_mean=float(y[~icu,i].mean()) if r["tested_mirnas"] else None,
             adjusted_icu_beta=float(beta[i]) if valid[i] else None,hc3_se=float(se[i]) if valid[i] else None,ci_low=float(beta[i]-crit*se[i]) if valid[i] else None,ci_high=float(beta[i]+crit*se[i]) if valid[i] else None,approx_p=float(p[i]) if valid[i] else None,holm_p=float(adj[i]),significant_holm=bool(significant[i]))
            rows.append(r)
            if r["tested_mirnas"]:
                sample_scores.extend(dict(model=name,method=r["method"],community=r["community"],subject_id=s,score=float(v)) for s,v in zip(sample.subject_id,y[:,i]))
        summ[name]=dict(subjects=n,icu=int(icu.sum()),female_icu=int((icu&sample.sex_male.eq("0").to_numpy()).sum()),estimable=int(valid.sum()),significant_holm=int(significant.sum()),max_leverage=leverage)
    tab=pd.DataFrame(rows);tab.to_csv(out/"module_icu_associations.csv",index=False)
    pd.DataFrame(sample_scores).to_csv(out/"module_subject_scores.csv.gz",index=False,compression="gzip")
    x=tab[tab.model=="primary"].merge(tab[tab.model=="depth_sensitivity"],on=["method","community"],suffixes=("_primary","_sensitivity"),validate="one_to_one")
    x["same_beta_direction"]=np.sign(x.adjusted_icu_beta_primary)==np.sign(x.adjusted_icu_beta_sensitivity)
    x["both_holm_significant"]=x.significant_holm_primary&x.significant_holm_sensitivity&x.same_beta_direction
    x.to_csv(out/"icu_sensitivity_comparison.csv",index=False)
    return summ,primary_replay,int(x.both_holm_significant.sum())

def main():
    require(ROOT.name.lower()=="phase2","Place in phase2/Scripts")
    out=ROOT/"Results"/"Step14A_Module_ICU_Association"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ");out.mkdir(parents=True,exist_ok=False)
    s=dict(step="P2-Step14A",status="BLOCKED_OR_ERROR",sources={k:v[2] for k,v in SOURCES.items()},script_sha256=sha(Path(__file__)),versions=dict(python=platform.python_version(),numpy=np.__version__,pandas=pd.__version__,scipy=scipy.__version__),phase1_access=False,errors=[])
    dump(out/"clinical_association_policy.json",POLICY)
    try:
        from contextlib import ExitStack
        with ExitStack() as stack:
            opened={k:source(k) for k in SOURCES};zs={k:stack.enter_context(v[1]) for k,v in opened.items()}
            z11,z12,z13,z14=[zs[k] for k in ["11D","12A","13A","13B"]]
            m=check_manifest(z11,"preprocessing_manifest.csv")
            for z in [z12,z13,z14]:check_manifest(z,"output_manifest.csv")
            s13=json.loads(z14.read("step13b_summary.json"));require(s13["status"]=="MODULE_NULL_COMPLETE_REVIEW_REQUIRED" and not s13["errors"] and s13["significant_both_schemes"]==12,"Step13B not ready")
            require(all(s13["sources"][k]==SOURCES[k][2] for k in ["11D","12A","13A"]),"Lineage mismatch")
            sm=csvz(z12,"replication_sample_design.csv");u=csvz(z11,"paired_sample_eligibility.csv")
            require(len(sm)==96 and all(sm[k].is_unique for k in ["subject_id","mrna_gsm","mirna_gsm"]) and sm[u.columns].equals(u),"Sample mismatch")
            require(sm.icu.astype(int).sum()==31 and sm.sex_male.astype(int).sum()==61,"Clinical metadata mismatch")
            e=csvz(z12,"primary_edge_results.csv");elig=csvz(z11,"stable_edge_eligibility.csv")
            require(len(e)==8968 and not e.duplicated(KEY).any() and e.estimable.eq("1").all(),"Edge family mismatch")
            require(set(map(tuple,e[KEY].to_numpy()))==set(map(tuple,elig.loc[elig.primary_eligible.eq("1"),KEY].to_numpy())),"Edge identity mismatch")
            genes=sorted(e.mRNA_id.unique());mirs=sorted(e.miRNA_id.unique());mats=[]
            for kind,selected,n in [("mrna",genes,6972),("mirna",mirs,32)]:
                f=csvz(z11,kind+"_feature_eligibility.csv");ids=f.loc[f.primary_eligible.eq("1"),"discovery_id"].tolist();require(len(ids)==n,"Feature mismatch")
                mats.append(matrix(opened["11D"][0].parent,m,kind,sm.subject_id.tolist(),ids,selected))
            mem=csvz(z13,"frozen_membership.csv");mods=csvz(z13,"module_replication.csv");mods=mods[mods.model.eq("primary")].copy();tests=csvz(z14,"module_null_tests.csv")
            require(len(mods)==38 and not mods.duplicated(["method","community"]).any(),"Module family mismatch")
            summ,err,both=analyze(sm,e,elig,mem,mods,genes,mirs,mats,tests,out)
            s.update(status="MODULE_ICU_ASSOCIATION_COMPLETE_REVIEW_REQUIRED",primary_score_replay_max_error=err,models=summ,both_holm_same_direction=both)
    except Exception as exc:
        s["errors"].append(str(exc));(out/"error_traceback.txt").write_text(traceback.format_exc(),encoding="utf-8")
    dump(out/"step14a_summary.json",s)
    pd.DataFrame([dict(file=p.name,bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/"output_manifest.csv",index=False)
    bundle=out/"Step14A_review_bundle.zip"
    with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p!=bundle:z.write(p,p.name)
    print("\n=== PHASE II / STEP 14A ===");print("Status:",s["status"]);print("Score replay max error:",s.get("primary_score_replay_max_error"))
    for k,v in s.get("models",{}).items():print(k,v)
    print("Both Holm significant, same direction:",s.get("both_holm_same_direction"));print("Upload:",bundle)
    for error in s["errors"]:print("Error:",error)
    print("Exploratory ICU associations; no independent clinical validation or Phase1 writes.")
    return int(bool(s["errors"]))
if __name__=="__main__":raise SystemExit(main())
