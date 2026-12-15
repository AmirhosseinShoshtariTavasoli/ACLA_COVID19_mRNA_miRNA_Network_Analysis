#!/usr/bin/env python3
"""Step 09A: conditional patient-level subsampling, read-only Phase1."""
import csv, gzip, hashlib, json, os, platform, traceback, zipfile
from pathlib import Path
from datetime import datetime, timezone
from importlib import metadata
from collections import Counter
os.environ["OPENBLAS_NUM_THREADS"]="1"
os.environ["MKL_NUM_THREADS"]="1"
os.environ["OMP_NUM_THREADS"]="1"
import numpy as np
import pandas as pd
from scipy.stats import rankdata, t

FILES = {'D4_FROZEN_ANALYSIS_COHORT_72.csv': ('GSE243219_NEW_PROJECT/04_NORMALIZATION/D4_DE_INPUT_BUNDLE_FREEZE_20260905_094110/D4_FROZEN_ANALYSIS_COHORT_72.csv', 'e7494dcafa6826759d391a137017fc4e0ac0f9288cfbc4457626f5e92a0e6f37'), 'D6B_MRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz': ('GSE243219_NEW_PROJECT/05_DIFFERENTIAL_EXPRESSION/D6B_SELECTION_FREEZE_20260905_103809/D6B_MRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz', '2b2b9a84da2e148938b53567150b885b55d7b61826def943b46b5e7036729eba'), 'D6B_MIRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz': ('GSE243219_NEW_PROJECT/05_DIFFERENTIAL_EXPRESSION/D6B_SELECTION_FREEZE_20260905_103809/D6B_MIRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz', 'ee0b3058c9533bdba675265cf652de66baab433f8a9109fdaa6ec898369dacc7'), 'D3B_MRNA_TMM_NORMALIZED_CPM_15083x72.csv.gz': ('GSE243219_NEW_PROJECT/03_QC_AND_FILTERING/D3B_FILTER_TMM_SAMPLE_QC_20260905_092809/D3B_MRNA_TMM_NORMALIZED_CPM_15083x72.csv.gz', 'eb3e349b3a2ec98b78ad432afac465647f2b6a638a885af0ca1cc635caf9a4b6'), 'D3B_MIRNA_TMM_NORMALIZED_CPM_428x72.csv.gz': ('GSE243219_NEW_PROJECT/03_QC_AND_FILTERING/D3B_FILTER_TMM_SAMPLE_QC_20260905_092809/D3B_MIRNA_TMM_NORMALIZED_CPM_428x72.csv.gz', '9f949d8a177d6079b04c305e9194054764d6fc37e4b16a2277e6557d6d87e41d'), 'D7A_FULL_DATA_ASSOCIATION_CANDIDATES.csv.gz': ('GSE243219_NEW_PROJECT/06_ASSOCIATION_AND_STABILITY/D7A_PRIMARY_ASSOCIATION_EXECUTION_20260905_105352/D7A_FULL_DATA_ASSOCIATION_CANDIDATES.csv.gz', 'c889168aa5a4e7567ff90026f90739b9a3800f35b299c57d6d8d05baf88fb17d'), 'D7C_FROZEN_STABLE_ASSOCIATION_EDGES.csv.gz': ('GSE243219_NEW_PROJECT/06_ASSOCIATION_AND_STABILITY/D7C_ASSOCIATION_STABILITY_AUDIT_EDGE_FREEZE_20260905_145214/D7C_FROZEN_STABLE_ASSOCIATION_EDGES.csv.gz', 'cb345218832e5318da8abbe4a46856c5afe0cd3e4ec7599130a7a6abc193b9e8')}
SEEDS = list(range(91000,91050))
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()
def dump(p,x):
    p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding="utf-8")
def group(s):
    k="".join(c for c in s.upper() if c.isalnum())
    for name,aliases in {"COVID19":{"COV","COVID","COVID19","C"},"HEALTHY":{"H","HEALTHY","HEALTHYCONTROL","HEALTHYCONTROLS","CONTROL"},"SEPSIS":{"P","SEPSIS","BACTERIALSEPSIS"}}.items():
        if k in aliases:return name
    raise ValueError("Unexpected disease label: "+s)
def matrix(p,cohort,features,modality,expected_n):
    # Explicit identifier mapping, not positional matching or fuzzy gene matching.
    with gzip.open(p,"rt",encoding="utf-8-sig",newline="") as f:
        header=next(csv.reader(f))
    if len(set(header[1:]))!=len(header)-1:raise ValueError("Duplicate column IDs")
    d=pd.read_csv(p,dtype={header[0]:str},keep_default_na=False)
    if d.shape!=(expected_n,73):raise ValueError(f"{modality} unexpected matrix shape {d.shape}")
    d=d.set_index(d.columns[0]); d.index=d.index.astype(str)
    if not d.index.is_unique or not set(features)<=set(d.index):raise ValueError("Feature alignment failed: "+modality)
    maps=[cohort["subject_id"].tolist(),cohort["mRNA_gsm" if modality=="MRNA" else "miRNA_gsm"].tolist()]
    matching=[x for x in maps if len(set(x))==72 and set(x)==set(d.columns)]
    if not matching or any(x!=matching[0] for x in matching):raise ValueError("Sample identity alignment failed: "+modality)
    a=d.loc[features,matching[0]].to_numpy(dtype=float)
    if not np.isfinite(a).all() or (a<0).any():raise ValueError("Invalid CPM")
    return a
def residual_ranks(x,g):
    r=rankdata(x,axis=1,method="average")
    for v in (0,1):
        sel=g==v
        if not sel.any():raise ValueError("Empty stratum")
        r[:,sel]-=r[:,sel].mean(axis=1,keepdims=True)
    norm=np.linalg.norm(r,axis=1)
    return np.divide(r,norm[:,None],out=np.zeros_like(r),where=norm[:,None]>1e-12),norm>1e-12
def bh(p):
    flat=p.ravel(); ix=np.argsort(flat,kind="stable"); n=len(flat)
    q=np.empty_like(flat)
    q[ix]=np.minimum(1,np.minimum.accumulate((flat[ix]*n/np.arange(1,n+1))[::-1])[::-1])
    return q.reshape(p.shape)
def assoc(x,y,g):
    a,valid_a=residual_ranks(x,g);b,valid_b=residual_ranks(y,g)
    rho=np.clip(a@b.T,-1,1)
    df=len(g)-3
    with np.errstate(divide="ignore",invalid="ignore"):
        stat=np.abs(rho)*np.sqrt(df/np.maximum(1-rho*rho,0))
    p=2*t.sf(stat,df)
    p[~(valid_a[:,None]&valid_b[None,:])]=1
    if not np.isfinite(p).all():raise ValueError("Invalid p-values")
    q=bh(p)
    return rho,(q<=.05)&(abs(rho)>=.30),int((~valid_a).sum()),int((~valid_b).sum())
def pairs(df,ai,bi):
    if df.duplicated(["mRNA_id","miRNA_id"]).any():raise ValueError("Duplicate pair")
    return np.array([ai[x] for x in df.mRNA_id]),np.array([bi[x] for x in df.miRNA_id])
def main():
    root=Path(__file__).resolve().parent.parent; archive=root.parent/"phase1"
    if root.name.lower()!="phase2" or not archive.is_dir():raise SystemExit("Place script inside phase2/Scripts")
    out=root/"Results"/"Step09A_Paired_Patient_Resampling"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out.mkdir(parents=True,exist_ok=False)
    summary={"status":"BLOCKED_OR_ERROR","phase1_write_operations_by_script":0}
    try:
        paths={}
        for name,(rel,want) in FILES.items():
            p=(archive/rel).resolve()
            if not p.is_relative_to(archive.resolve()) or sha(p)!=want:raise ValueError("Frozen input hash mismatch: "+name)
            paths[name]=p
        contract={"script_sha256":sha(Path(__file__)),"inputs":FILES,"python":platform.python_version(),
                  "packages":{k:metadata.version(k) for k in ["numpy","pandas","scipy"]},
                  "seeds":SEEDS,"design":"50 stratified 80% subsamples without replacement; paired assays use identical subject indices; 28 COVID and 12 healthy; frozen normalized CPM and DE feature universe; within-subset average ranks, group-centered rank residuals, two-sided t approximation df=n-3, BH across all 348705 pairs, FDR <= .05 and abs(rho)>=.30; zero variance pairs p=1",
                  "primary_metrics":["stable reference edge same-sign thresholded recovery","candidate graph Jaccard","edge sign agreement conditional on selection","node coverage"],
                  "limitations":["Conditional on full-cohort normalization and DE selection, not end-to-end pipeline replication or independent validation","No nested 500-bootstrap filter; compare with D7A candidate graph separately from D7C stable graph","Reduced sample size changes statistical power; resamples not independent biological cohorts","No significance claims based on resample frequencies","No algorithm execution in this step"],
                  "failure_policy":"Full-data replay must match historical candidate pairs and rho within 1e-8; block on discrepancy; no replacement seeds."}
        dump(out/"resampling_contract.json",contract)
        read=lambda name:pd.read_csv(paths[name],dtype=str,keep_default_na=False)
        co=read("D4_FROZEN_ANALYSIS_COHORT_72.csv")
        if len(co)!=72 or any(not co[k].is_unique for k in ["subject_id","mRNA_gsm","miRNA_gsm"]):raise ValueError("Cohort identity mismatch")
        gr=co.disease_state.map(group).to_numpy()
        if Counter(gr)!=Counter({"COVID19":35,"HEALTHY":15,"SEPSIS":22}):raise ValueError("Cohort groups mismatch")
        a=sorted(read("D6B_MRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz").feature_id.tolist())
        b=sorted(read("D6B_MIRNA_PRIMARY_COVID_ASSOCIATION_CANDIDATES.csv.gz").feature_id.tolist())
        if len(a)!=8505 or len(set(a))!=8505 or len(b)!=41 or len(set(b))!=41:raise ValueError("Feature universe mismatch")
        ai={v:i for i,v in enumerate(a)};bi={v:i for i,v in enumerate(b)}
        x=matrix(paths["D3B_MRNA_TMM_NORMALIZED_CPM_15083x72.csv.gz"],co,a,"MRNA",15083)
        y=matrix(paths["D3B_MIRNA_TMM_NORMALIZED_CPM_428x72.csv.gz"],co,b,"MIRNA",428)
        c=read("D7A_FULL_DATA_ASSOCIATION_CANDIDATES.csv.gz");st=read("D7C_FROZEN_STABLE_ASSOCIATION_EDGES.csv.gz")
        ci,cj=pairs(c,ai,bi);si,sj=pairs(st,ai,bi)
        if len(c)!=11576 or len(st)!=11531:raise ValueError("Historical count mismatch")
        ref=np.zeros((len(a),len(b)),bool);ref[ci,cj]=True
        stable=np.zeros_like(ref);stable[si,sj]=True
        if np.any(stable&~ref):raise ValueError("Stable pair outside candidates")
        full=np.flatnonzero(gr!="SEPSIS")
        rho,selected,za,zb=assoc(x[:,full],y[:,full],(gr[full]=="COVID19").astype(int))
        diff=float(np.max(abs(rho[ci,cj]-c.partial_spearman_rho.astype(float).to_numpy())))
        stable_diff=float(np.max(abs(rho[si,sj]-st.partial_spearman_rho.astype(float).to_numpy())))
        replay={"candidate_count":int(selected.sum()),"candidate_symmetric_difference":int((selected^ref).sum()),"max_candidate_rho_error":diff,"max_stable_rho_error":stable_diff,"constant_mrna":za,"constant_mirna":zb}
        summary["full_data_replay"]=replay;dump(out/"full_data_replay.json",replay)
        if (selected^ref).any() or max(diff,stable_diff)>1e-8:raise ValueError("Full-data association replay mismatch; review before resampling")
        print("Full-data association replay: PASS (11576 candidates)",flush=True)
        pos=np.flatnonzero(gr=="COVID19");neg=np.flatnonzero(gr=="HEALTHY")
        records=[]; selected_counts=np.zeros(len(st),dtype=np.int16); same_counts=selected_counts.copy(); signs_counts=selected_counts.copy()
        sample_indices=[]; edge_arrays={}
        for k,seed in enumerate(SEEDS):
            rng=np.random.default_rng(seed)
            ix=np.sort(np.r_[rng.choice(pos,28,replace=False),rng.choice(neg,12,replace=False)])
            sample_indices.append(ix)
            r,sel,ca,cb=assoc(x[:,ix],y[:,ix],(gr[ix]=="COVID19").astype(int))
            signs=np.sign(r[si,sj])==np.sign(rho[si,sj]);keep=sel[si,sj];same=keep&signs
            selected_counts+=keep;same_counts+=same;signs_counts+=signs
            ii,jj=np.where(sel);edge_arrays[f"seed_{seed}"]=np.column_stack((ii,jj,np.sign(r[ii,jj]))).astype(np.int32)
            overlap=int((sel&ref).sum());union=int((sel|ref).sum())
            records.append(dict(seed=seed,n_covid=28,n_healthy=12,selected_edges=int(sel.sum()),candidate_overlap=overlap,candidate_jaccard=overlap/union,stable_edges_retained=int(keep.sum()),stable_same_sign=int(same.sum()),stable_same_sign_fraction=float(same.mean()),stable_sign_agreement_all=float(signs.mean()),stable_sign_agreement_selected=float(same.sum()/keep.sum()) if keep.any() else None,mrna_nodes=int(sel.any(axis=1).sum()),mirna_nodes=int(sel.any(axis=0).sum()),constant_mrna=ca,constant_mirna=cb))
            if (k+1)%10==0:print(f"Subsamples {k+1}/50 complete",flush=True)
        pd.DataFrame(records).to_csv(out/"resample_metrics.csv",index=False)
        pd.DataFrame({"mRNA_id":st.mRNA_id,"miRNA_id":st.miRNA_id,"full_rho":rho[si,sj],"selected_frequency":selected_counts/len(SEEDS),"same_sign_selected_frequency":same_counts/len(SEEDS),"sign_agreement_frequency":signs_counts/len(SEEDS)}).to_csv(out/"stable_edge_resampling.csv",index=False)
        # Retain exact graph arrays and index maps locally for Step09B.
        np.savez_compressed(out/"resampled_graphs.npz",**edge_arrays)
        dump(out/"graph_index.json",{"mrna":a,"mirna":b,"seeds":SEEDS,"encoding":"rows: mRNA index, miRNA index, sign","sample_indices":[i.tolist() for i in sample_indices],"cohort_subject_ids":co.subject_id.tolist()})
        tab=pd.DataFrame(records)
        med={k:float(tab[k].median()) for k in ["selected_edges","candidate_jaccard","stable_same_sign_fraction","stable_sign_agreement_all","mrna_nodes","mirna_nodes"]}
        summary.update(status="RESAMPLING_COMPLETE_REVIEW_REQUIRED",draws=len(records),median=med,stable_edges_same_sign_frequency_ge_80=int((same_counts>=.8*len(SEEDS)).sum()),local_graph_sha256=sha(out/"resampled_graphs.npz"),local_index_sha256=sha(out/"graph_index.json"))
    except Exception as e:
        summary["error"]=str(e);(out/"error.txt").write_text(traceback.format_exc(),encoding="utf-8")
    dump(out/"step09a_summary.json",summary)
    bundle=out/"Step09A_review_bundle.zip"
    with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p.is_file() and p.name not in {bundle.name,"resampled_graphs.npz","graph_index.json"}:z.write(p,p.name)
    print("\n=== PHASE II / STEP 09A ===")
    print("Status:",summary["status"])
    print("Replay:",summary.get("full_data_replay"))
    print("Draws:",summary.get("draws",0),"| Median:",summary.get("median"))
    print("Stable edges with >=80% same-sign selection:",summary.get("stable_edges_same_sign_frequency_ge_80"))
    if "error" in summary:print("Error:",summary["error"])
    print("Upload:",bundle)
    print("Conditional resampling only; no new DE fit or Phase1 writes.")
    return 0 if summary["status"]=="RESAMPLING_COMPLETE_REVIEW_REQUIRED" else 1
if __name__=="__main__":raise SystemExit(main())
