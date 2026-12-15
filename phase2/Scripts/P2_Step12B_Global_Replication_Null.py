#!/usr/bin/env python3
"""Step 12B: post-Step12A dependence-aware global association check.
Whole-modality residual randomization; approximate conditional null, not exact inference.
Reads only Phase2 and never modifies upstream files.
"""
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
B=999
SEED=12062026
POLICY={
 "timing":"Analysis specified after Step12A results were observed; supportive, not a prospectively independent confirmatory test.",
 "primary_statistic":"Unweighted mean of external partial Spearman correlations multiplied by frozen discovery signs across all 8968 eligible edges.",
 "secondary_descriptive":["Fraction of sign concordance","Macro-average of miRNA-specific mean aligned correlations (each miRNA equally weighted)"],
 "null":"Global absence of cross-modal residual association conditional on fitted sex and log10 library depths; randomize all miRNA residual rows jointly across subjects within sex, then reproject on the same covariate design and renormalize. Preserve mRNA matrix and frozen edge set.",
 "sensitivity":"Common subject-wise Rademacher multiplier for all miRNA residuals, reproject and normalize; approximate under residual symmetry.",
 "replicates_per_scheme":B,"seed":SEED,"rank_p":"(1 + count(null statistic >= observed))/(B+1), one sided; primary statistic only; sensitivity does not rescue primary failure.",
 "limitations":["Residual permutation with continuous covariates and unequal leverage is approximate, not an exact randomization test. Wild sign flips also require assumptions; no claim of exact calibration.","All modalities remain subject to compositional and unmeasured confounding. Null is not disease specificity, regulatory causality, or edge-level FDR.","Eligibility and discovery signs remain fixed. Shared-node and same-subject dependence are retained in each randomization. No independent-edge binomial test.","Zero residual norms in a randomization trigger a block; no silent dropping or replacement."]}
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
def statistic(a,b,ii,jj,sgn,nmir):
    rho=np.clip((a@b.T)[ii,jj],-1,1)
    aligned=rho*sgn
    macro=np.bincount(jj,weights=aligned,minlength=nmir)/np.bincount(jj,minlength=nmir)
    return {"mean_aligned_rho":float(aligned.mean()),"same_direction_fraction":float((aligned>0).mean()),"macro_mean_aligned_rho":float(macro.mean())},rho
def randomized(a,raw_b,q,sex,ii,jj,sgn,nrep,seed,scheme):
    rng=np.random.default_rng(seed);blocks=[np.flatnonzero(sex==g) for g in np.unique(sex)]
    out=[]
    for rep in range(nrep):
        if scheme=="sex_block_permutation":
            ix=np.arange(len(sex))
            for block in blocks:ix[block]=rng.permutation(block)
            v=raw_b[:,ix]
        elif scheme=="wild_sign_flip":
            v=raw_b*rng.choice([-1.,1.],size=len(sex))[None,:]
        else:raise ValueError("Invalid scheme")
        b=unit(project(v,q))
        t,_=statistic(a,b,ii,jj,sgn,len(raw_b))
        out.append({"scheme":scheme,"replicate":rep+1,**t})
        if (rep+1)%100==0 or rep+1==nrep:print(f"{scheme}: {rep+1}/{nrep}",flush=True)
    return out
def main():
    require(ROOT.name.lower()=="phase2","Place in phase2/Scripts")
    out=ROOT/"Results"/"Step12B_Global_Replication_Null"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out.mkdir(parents=True,exist_ok=False)
    s={"step":"P2-Step12B","status":"BLOCKED_OR_ERROR","sources":{k:v[2] for k,v in SOURCES.items()},"script_sha256":sha(Path(__file__)),"versions":{"python":platform.python_version(),"numpy":np.__version__,"pandas":pd.__version__,"scipy":scipy.__version__},"phase1_access":False,"errors":[]}
    dump(out/"global_null_policy.json",POLICY)
    try:
        p11,z11=source("11D");_,z12=source("12A")
        with z11,z12:
            m=check_manifest(z11,"preprocessing_manifest.csv");check_manifest(z12,"output_manifest.csv")
            summary=json.loads(z12.read("step12a_summary.json"))
            require(summary["status"]=="EXTERNAL_REPLICATION_COMPLETE_REVIEW_REQUIRED" and not summary["errors"],"Step12A not ready")
            require(summary["sources"]["11D"]==SOURCES["11D"][2],"Upstream lineage mismatch")
            sm=csvz(z12,"replication_sample_design.csv")
            u=csvz(z11,"paired_sample_eligibility.csv")
            require(len(sm)==96 and all(sm[k].is_unique for k in ["subject_id","mrna_gsm","mirna_gsm"]) and sm[u.columns].equals(u),"Sample mismatch")
            require((sm.primary_include=="1").all() and sm.sex_male.astype(int).sum()==61,"Sample cohort mismatch")
            e=csvz(z12,"primary_edge_results.csv")
            key=["mRNA_id","miRNA_id"]
            require(len(e)==8968 and not e.duplicated(key).any() and (e.estimable=="1").all(),"Frozen family mismatch")
            elig=csvz(z11,"stable_edge_eligibility.csv")
            require(set(map(tuple,e[key].to_numpy()))==set(map(tuple,elig.loc[elig.primary_eligible=="1",key].to_numpy())),"Eligible edge identity mismatch")
            genes=sorted(e.mRNA_id.unique());mirs=sorted(e.miRNA_id.unique())
            require(len(genes)==3681 and len(mirs)==32,"Unexpected tested node universe")
            mats=[]
            for kind,selected,n in [("mrna",genes,6972),("mirna",mirs,32)]:
                f=csvz(z11,kind+"_feature_eligibility.csv");ids=f.loc[f.primary_eligible=="1","discovery_id"].tolist()
                require(len(ids)==n and len(set(ids))==n,"Eligible feature count mismatch")
                mats.append(matrix(p11.parent,m,kind,sm.subject_id.tolist(),ids,selected))
            ii=e.mRNA_id.map({g:i for i,g in enumerate(genes)}).to_numpy(int)
            jj=e.miRNA_id.map({g:i for i,g in enumerate(mirs)}).to_numpy(int)
            sgn=np.sign(e.full_rho.to_numpy(float));require((abs(sgn)==1).all(),"Invalid discovery signs")
            q,sex=design(sm);a=unit(residuals(mats[0],q));raw_b=residuals(mats[1],q);b=unit(raw_b)
            obs,rho=statistic(a,b,ii,jj,sgn,len(mirs))
            err=float(np.max(np.abs(rho-e.external_rho.to_numpy(float))))
            require(err<1e-9 and int(np.sum(rho*sgn>0))==6442,"Step12A effect replay mismatch")
            s["replay_max_rho_error"]=err;s["observed"]=obs
            print("Step12A effect replay: PASS",flush=True)
            rows=randomized(a,raw_b,q,sex,ii,jj,sgn,B,SEED,"sex_block_permutation")
            rows+=randomized(a,raw_b,q,sex,ii,jj,sgn,B,SEED+1,"wild_sign_flip")
            tab=pd.DataFrame(rows);tab.to_csv(out/"global_null_draws.csv",index=False)
            tests={}
            for scheme,g in tab.groupby("scheme"):
                v=g.mean_aligned_rho.to_numpy()
                count=int((v>=obs["mean_aligned_rho"]).sum())
                tests[scheme]={"replicates":len(v),"observed":obs["mean_aligned_rho"],"null_median":float(np.median(v)),"null_025":float(np.quantile(v,.025)),"null_975":float(np.quantile(v,.975)),"exceedances":count,"approx_rank_p":(1+count)/(len(v)+1),"descriptive_null_median_sign_agreement":float(g.same_direction_fraction.median()),"descriptive_null_median_macro_mean":float(g.macro_mean_aligned_rho.median())}
            s.update(status="GLOBAL_NULL_COMPLETE_REVIEW_REQUIRED",tests=tests)
    except Exception as exc:
        s["errors"].append(str(exc));(out/"error_traceback.txt").write_text(traceback.format_exc(),encoding="utf-8")
    dump(out/"step12b_summary.json",s)
    pd.DataFrame([{"file":p.name,"bytes":p.stat().st_size,"sha256":sha(p)} for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/"output_manifest.csv",index=False)
    bundle=out/"Step12B_review_bundle.zip"
    with zipfile.ZipFile(bundle,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p!=bundle:z.write(p,p.name)
    print("\n=== PHASE II / STEP 12B ===")
    print("Status:",s["status"]);print("Observed:",s.get("observed"))
    for name,val in s.get("tests",{}).items():print(name,val)
    for err in s["errors"]:print("Error:",err)
    print("Upload:",bundle);print("Supportive approximate global null; no Phase1 access.")
    return int(bool(s["errors"]))
if __name__=="__main__":raise SystemExit(main())
