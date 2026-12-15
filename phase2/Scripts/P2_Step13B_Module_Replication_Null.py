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
B=1999
SEED=13062026
POLICY={
 "timing":"Post-hoc localization after Step13A descriptive outcomes; exploratory, not independent confirmation.",
 "family":"All 38 frozen discovery modules; every estimable module included, including small modules. Holm adjustment across the full family separately for each null scheme.",
 "statistic":"Mean of per-miRNA mean discovery-direction-aligned external partial Spearman rho within each module; equal weight per eligible miRNA.",
 "null":"Joint within-sex residual permutation across all miRNAs, reproject on original covariate design and normalize; sensitivity common subject-wise wild sign flip. Same draws for all modules.",
 "replicates_per_scheme":B,"seed":SEED,"alpha":0.05,
 "limitations":["Approximate residual randomization with continuous depth covariates, not exact inference. Holm relies on valid marginal p-values; interpret adjusted p-values as supportive.","Tests positive mean direction-aligned signal against no cross-modal association, not specificity or within-versus-between superiority.","Same external cohort as Step12A/13A. No independent confirmation of selected modules. Small modules and single-miRNA modules are flagged.","No causal or clinical claims. No Phase1 access."]
}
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

def prepare_weights(e,membership,modules,a,ii,jj,sgn,nmir):
    # For each module and miRNA sum signed unit mRNA residuals, divided by
    # edge count for that miRNA and number of tested miRNAs. Dot with b gives
    # the exact macro mean without recomputing the full cross-modal matrix.
    weights=[]; records=[]
    for method,g in modules.groupby("method",sort=False):
        m=membership[membership.method==method]
        require(len(m)==4508 and m.node.is_unique and m.run.nunique()==1,"Frozen membership mismatch "+method)
        part=m.set_index("node").community
        left=e.mRNA_id.map(part); right=e.miRNA_id.map(part)
        require(not left.isna().any() and not right.isna().any(),"Missing membership")
        for r in g.itertuples(index=False):
            ix=np.flatnonzero((left==r.community)&(right==r.community))
            require(len(ix)==int(r.estimable_edges),"Module edge count mismatch")
            w=np.zeros((nmir,a.shape[1]))
            n=len(np.unique(jj[ix]))
            require(n==int(r.distinct_tested_mirna),"Module miRNA count mismatch")
            if n:
                for j in np.unique(jj[ix]):
                    k=ix[jj[ix]==j]
                    w[j]=(a[ii[k]]*sgn[k,None]).mean(axis=0)/n
            weights.append(w)
            records.append(dict(method=method,run=r.run,community=r.community,eligible_edges=len(ix),
                                tested_mirnas=n,expected=float(r.macro_mean_aligned_rho) if n else None,
                                small_module=bool(len(ix)<20 or n<2)))
    return np.asarray(weights),records

def draws(w,raw_b,q,sex,B,seed,scheme):
    rng=np.random.default_rng(seed)
    blocks=[np.flatnonzero(sex==g) for g in np.unique(sex)]
    out=np.empty((B,len(w)))
    W=w.reshape(len(w),-1)
    for rep in range(B):
        if scheme=="sex_block_permutation":
            ix=np.arange(len(sex))
            for block in blocks:ix[block]=rng.permutation(block)
            v=raw_b[:,ix]
        elif scheme=="wild_sign_flip":
            v=raw_b*rng.choice([-1.,1.],size=len(sex))[None,:]
        else:raise ValueError("Invalid scheme")
        out[rep]=W@unit(project(v,q)).ravel()
        if (rep+1)%500==0 or rep+1==B: print(f"{scheme}: {rep+1}/{B}",flush=True)
    return out

def main():
    require(ROOT.name.lower()=="phase2","Place in phase2/Scripts")
    out=ROOT/"Results"/"Step13B_Module_Replication_Null"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out.mkdir(parents=True,exist_ok=False)
    s=dict(step="P2-Step13B",status="BLOCKED_OR_ERROR",sources={k:v[2] for k,v in SOURCES.items()},script_sha256=sha(Path(__file__)),versions=dict(python=platform.python_version(),numpy=np.__version__,pandas=pd.__version__,scipy=scipy.__version__),phase1_access=False,errors=[])
    dump(out/"module_null_policy.json",POLICY)
    try:
        p11,z11=source("11D");_,z12=source("12A");_,z13=source("13A")
        with z11,z12,z13:
            m=check_manifest(z11,"preprocessing_manifest.csv");check_manifest(z12,"output_manifest.csv");check_manifest(z13,"output_manifest.csv")
            s13=json.loads(z13.read("step13a_summary.json"))
            require(s13["status"]=="COMMUNITY_REPLICATION_COMPLETE_REVIEW_REQUIRED" and not s13["errors"],"Step13A not ready")
            require(all(s13["sources"][k]==SOURCES[k][2] for k in ["11D","12A"]),"Lineage mismatch")
            sm=csvz(z12,"replication_sample_design.csv");u=csvz(z11,"paired_sample_eligibility.csv")
            require(len(sm)==96 and all(sm[k].is_unique for k in ["subject_id","mrna_gsm","mirna_gsm"]) and sm[u.columns].equals(u),"Sample mismatch")
            require((sm.primary_include=="1").all() and sm.sex_male.astype(int).sum()==61,"Sample cohort mismatch")
            e=csvz(z12,"primary_edge_results.csv"); key=["mRNA_id","miRNA_id"]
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
            rho=np.clip((a@b.T)[ii,jj],-1,1)
            err=float(np.max(np.abs(rho-e.external_rho.to_numpy(float))))
            require(err<1e-9,"Step12A effect replay mismatch")
            mem=csvz(z13,"frozen_membership.csv"); mods=csvz(z13,"module_replication.csv")
            mods=mods[mods.model=="primary"].copy()
            require(len(mods)==38 and not mods.duplicated(["method","community"]).any(),"Module family mismatch")
            w,recs=prepare_weights(e,mem,mods,a,ii,jj,sgn,len(mirs))
            valid=np.array([r["tested_mirnas"]>0 for r in recs])
            require(valid.any(),"No estimable modules")
            obs=w.reshape(len(w),-1)@b.ravel()
            err2=max(abs(obs[i]-r["expected"]) for i,r in enumerate(recs) if valid[i])
            require(err2<1e-9,"Step13A module replay mismatch")
            s.update(edge_replay_max_error=err,module_replay_max_error=float(err2),modules_total=len(recs),modules_estimable=int(valid.sum()))
            print("Edge and module replay: PASS",flush=True)
            result=[]; nullrows=[]
            for k,scheme in enumerate(["sex_block_permutation","wild_sign_flip"]):
                v=draws(w,raw_b,q,sex,B,SEED+k,scheme)
                pv=(1+(v[:,valid]>=obs[valid][None,:]-1e-12).sum(axis=0))/(B+1)
                # Retain all frozen modules in family, even if unestimable (p=1).
                fullp=np.ones(len(recs));fullp[valid]=pv;adj=holm(fullp)
                for i,r in enumerate(recs):
                    row={**r,"scheme":scheme,"observed_macro_rho":float(obs[i]) if valid[i] else None,
                         "null_median":float(np.median(v[:,i])) if valid[i] else None,
                         "null_025":float(np.quantile(v[:,i],.025)) if valid[i] else None,
                         "null_975":float(np.quantile(v[:,i],.975)) if valid[i] else None,
                         "approx_rank_p":float(fullp[i]) if valid[i] else None,
                         "holm_p":float(adj[i]) if valid[i] else None,
                         "positive_signal_holm":bool(valid[i] and obs[i]>0 and adj[i]<=.05)}
                    result.append(row)
                    if valid[i]:
                        nullrows.extend(dict(scheme=scheme,replicate=j+1,method=r["method"],community=r["community"],macro_rho=float(x)) for j,x in enumerate(v[:,i]))
            tab=pd.DataFrame(result);tab.to_csv(out/"module_null_tests.csv",index=False)
            pd.DataFrame(nullrows).to_csv(out/"module_null_draws.csv.gz",index=False,compression="gzip")
            pivot=tab.pivot(index=["method","community"],columns="scheme",values="positive_signal_holm")
            s["significant_both_schemes"]=int(pivot.all(axis=1).sum())
            s["significant_by_scheme"]={str(k):int(v) for k,v in tab.groupby("scheme").positive_signal_holm.sum().items()}
            s["status"]="MODULE_NULL_COMPLETE_REVIEW_REQUIRED"
    except Exception as exc:
        s["errors"].append(str(exc));(out/"error_traceback.txt").write_text(traceback.format_exc(),encoding="utf-8")
    dump(out/"step13b_summary.json",s)
    pd.DataFrame([dict(file=p.name,bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/"output_manifest.csv",index=False)
    bundle=out/"Step13B_review_bundle.zip"
    with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p!=bundle:z.write(p,p.name)
    print("\n=== PHASE II / STEP 13B ===")
    print("Status:",s["status"]);print("Modules:",s.get("modules_estimable"),"/",s.get("modules_total"))
    print("Significant by scheme:",s.get("significant_by_scheme"));print("Both schemes:",s.get("significant_both_schemes"))
    for err in s["errors"]:print("Error:",err)
    print("Upload:",bundle);print("Exploratory fixed-module localization; no Phase1 access.")
    return int(bool(s["errors"]))
if __name__=="__main__":raise SystemExit(main())
