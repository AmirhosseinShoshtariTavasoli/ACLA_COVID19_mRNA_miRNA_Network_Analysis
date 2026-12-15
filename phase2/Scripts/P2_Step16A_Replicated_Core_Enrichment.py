"""Covid-03 / Phase II Step 16A: exploratory functional enrichment of replicated genes."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, io, json, zipfile, time, traceback
import pandas as pd
import requests

BASE="https://biit.cs.ut.ee/gprofiler/api"
SOURCES={
 "15B":("Step15B_Replicated_Evidence_Core","20261215T061332_032317Z","Step15B_review_bundle.zip","e67fdb71906d699da03ead5bb7ff8b93f7989ceaf7492c04805991aedc09ed62"),
 "11C":("Step11C_External_Identifier_Harmonization","20261214T201610_666997Z","Step11C_review_bundle.zip","3de824e3ad64dc3398d4df2f21b754bc4271c1eb83f776bc5c97779b0393ae7f")
}
POLICY={
 "timing":"Exploratory; specified after Step15B, before pathway results.",
 "global_queries":["conservative_core","core_and_stable","core_regulatory","robust_bh"],
 "module_queries":["conservative_core"],
 "background":"Global: all eligible discovery mRNA endpoints. Module: eligible internal mRNA endpoints of that same frozen module.",
 "identifier":"Exact one-to-one external Ensembl gene IDs from Step11C; no new alias conversion.",
 "sources":["GO:BP","REAC"],"minimum_query_size":5,"minimum_background_size":10,
 "correction":"g:Profiler Bonferroni within query, plus conservative Bonferroni multiplier 42 across all four global and 38 planned module queries, including skipped queries.",
 "alpha":0.05,
 "limitations":["Ordinary ORA assumes gene exchangeability; degree and miRNA composition may confound selected sets.","Modules and gene sets overlap; no independent pathway confirmation.","No clinical or causal interpretation. No Phase1 access."]
}
def need(condition,message):
 if not condition: raise ValueError(message)
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
 return h.hexdigest()
def dump(p,data):
 p.write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")
def verify(p,k):
 need(sha(p)==SOURCES[k][3],"Source hash mismatch "+k)
 with zipfile.ZipFile(p) as z:
  need(z.testzip() is None,"Bad ZIP "+k)
  if "output_manifest.csv" in z.namelist():
   for r in pd.read_csv(io.BytesIO(z.read("output_manifest.csv"))).itertuples():
    b=z.read(r.file)
    need(len(b)==r.bytes and hashlib.sha256(b).hexdigest()==r.sha256,"Manifest mismatch "+r.file)
def plan(paths):
 for k,p in paths.items():verify(p,k)
 with zipfile.ZipFile(paths["15B"]) as z:
  genes=pd.read_csv(io.BytesIO(z.read("enrichment_gene_sets.csv.gz")),compression="gzip",dtype=str,keep_default_na=False)
 with zipfile.ZipFile(paths["11C"]) as z:
  mapping=pd.read_csv(io.BytesIO(z.read("mrna_identifier_mapping.csv")),dtype=str,keep_default_na=False)
 need(len(genes)==34203 and not genes.duplicated().any(),"Gene set record mismatch")
 mapping=mapping[mapping.status=="mapped"]
 need(not mapping.discovery_id.duplicated().any() and not mapping.external_id.duplicated().any(),"Ambiguous mapping")
 mp=dict(zip(mapping.discovery_id,mapping.external_id))
 need(set(genes.mRNA_id)<=set(mp),"Missing Ensembl mapping")
 need(mapping.external_id.str.fullmatch(r"ENSG[0-9]+").all(),"Invalid Ensembl identifier")
 rows=[]; payloads={}; source_rows=[]
 for (method,run,community),g in genes.groupby(["method","run","community"],sort=True):
  sets={k:set(v.mRNA_id) for k,v in g.groupby("gene_set")}
  bg=sets["eligible_background"]
  labels=POLICY["global_queries"] if method=="all_network" else POLICY["module_queries"]
  if method=="all_network": need(len(bg)==3681,"Global background mismatch")
  for label in labels:
   q=sets.get(label,set())
   need(q<=bg,"Query outside background")
   ident=f"q{len(rows)+1:03d}"
   reason=""
   if len(bg)<10:reason="background_lt_10"
   elif len(q)<5:reason="query_lt_5"
   elif q==bg:reason="query_equals_background"
   rows.append(dict(query_id=ident,method=method,run=run,community=community,gene_set=label,query_genes=len(q),background_genes=len(bg),status="SKIP" if reason else "PLANNED",reason=reason))
   for symbol in sorted(bg):
    source_rows.append(dict(query_id=ident,mRNA_id=symbol,ensembl_id=mp[symbol],in_query=int(symbol in q)))
   if not reason:
    payloads[ident]={"organism":"hsapiens","query":sorted(mp[x] for x in q),"background":sorted(mp[x] for x in bg),"domain_scope":"custom","sources":POLICY["sources"],"ordered":False,"all_results":True,"no_evidences":True,"significance_threshold_method":"bonferroni","user_threshold":0.05}
 need(len(rows)==42,"Expected 42 planned query definitions")
 return pd.DataFrame(rows),payloads,pd.DataFrame(source_rows)
def request(session,method,url,**kwargs):
 error=None
 for i in range(3):
  try:
   r=session.request(method,url,timeout=(30,180),**kwargs)
   r.raise_for_status()
   data=r.json()
   need(isinstance(data,dict),"Invalid JSON response")
   if data.get("error"):raise ValueError(str(data["error"]))
   return data
  except (requests.RequestException,ValueError) as e:
   error=e
   if i<2: time.sleep(2**(i+1))
 raise RuntimeError(f"API request failed: {error}")
def parse(ident,data,payload):
 need(isinstance(data.get("result"),list) and isinstance(data.get("meta"),dict),"API result/meta missing")
 rows=[]
 for t in data["result"]:
  source=t["source"];p=float(t["p_value"])
  n=int(t["query_size"]);N=int(t["effective_domain_size"]);K=int(t["term_size"]);k=int(t["intersection_size"])
  need(source in POLICY["sources"],"Unexpected source")
  need(0<=p<=1 and 0<=k<=min(n,K) and n<=N and K<=N and n<=len(payload["query"]) and N<=len(payload["background"]),"Unexpected enrichment counts")
  rows.append(dict(query_id=ident,source=source,term_id=t["native"],term_name=t["name"],p_bonferroni_query=p,p_bonferroni_all_42=min(1.,p*42),significant_query=int(p<=.05),significant_all_42=int(p*42<=.05),query_size=n,effective_domain_size=N,term_size=K,intersection_size=k,fold_enrichment=(k*N/(n*K) if n*K else None)))
 need(len({(r["source"],r["term_id"]) for r in rows})==len(rows),"Duplicate term records")
 return rows
def run(root,paths):
 out=root/"Results"/"Step16A_Replicated_Core_Enrichment"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
 out.mkdir(parents=True,exist_ok=False)
 (out/"api").mkdir()
 summary={"step":"P2-Step16A","status":"BLOCKED_OR_ERROR","script_sha256":sha(Path(__file__)),"sources":{},"errors":[]}
 dump(out/"enrichment_policy.json",POLICY)
 rows=[];queries=None
 try:
  queries,payloads,gene_rows=plan(paths)
  summary["sources"]={k:sha(p) for k,p in paths.items()}
  queries.to_csv(out/"query_plan.csv",index=False)
  gene_rows.to_csv(out/"query_gene_membership.csv.gz",index=False,compression="gzip")
  with requests.Session() as session:
   session.headers.update({"User-Agent":"Phase2-COVID19-research/1.0","Accept":"application/json"})
   version_before=request(session,"GET",BASE+"/util/data_versions/",params={"organism":"hsapiens"})
   dump(out/"api"/"versions_before.json",version_before)
   for i,(ident,payload) in enumerate(payloads.items(),1):
    dump(out/"api"/(ident+"_request.json"),payload)
    data=request(session,"POST",BASE+"/gost/profile/",json=payload)
    dump(out/"api"/(ident+"_response.json"),data)
    records=parse(ident,data,payload)
    rows.extend(records)
    queries.loc[queries.query_id==ident,"status"]="COMPLETE"
    print(f"{ident} {i}/{len(payloads)}: {len(records)} term records",flush=True)
    time.sleep(.25)
   version_after=request(session,"GET",BASE+"/util/data_versions/",params={"organism":"hsapiens"})
   dump(out/"api"/"versions_after.json",version_after)
   need(version_before==version_after,"Annotation versions changed during run")
  summary["status"]="ENRICHMENT_COMPLETE_REVIEW_REQUIRED"
 except Exception as exc:
  summary["errors"].append(str(exc));(out/"traceback.txt").write_text(traceback.format_exc(),encoding="utf-8")
 if queries is not None:
  queries.to_csv(out/"query_plan.csv",index=False)
  summary.update(planned_queries=len(queries),completed_queries=int((queries.status=="COMPLETE").sum()),skipped_queries=int((queries.status=="SKIP").sum()))
 cols=["query_id","source","term_id","term_name","p_bonferroni_query","p_bonferroni_all_42","significant_query","significant_all_42","query_size","effective_domain_size","term_size","intersection_size","fold_enrichment"]
 results=pd.DataFrame(rows,columns=cols)
 results.to_csv(out/"enrichment_all_terms.csv.gz",index=False,compression="gzip")
 results[results.significant_all_42==1].sort_values(["query_id","p_bonferroni_all_42"]).to_csv(out/"enrichment_significant_all42.csv",index=False)
 summary["term_records"]=len(results)
 summary["significant_all_42"]=int(results.significant_all_42.sum())
 if queries is not None:
  for r in queries[queries.method=="all_network"].itertuples():
   sub=results[results.query_id==r.query_id]
   print(r.gene_set,{"genes":r.query_genes,"terms":len(sub),"significant_query":int(sub.significant_query.sum()),"significant_all_42":int(sub.significant_all_42.sum())})
 dump(out/"step16a_summary.json",summary)
 manifest=[]
 for p in sorted(out.rglob("*")):
  if p.is_file():manifest.append(dict(file=p.relative_to(out).as_posix(),bytes=p.stat().st_size,sha256=sha(p)))
 pd.DataFrame(manifest).to_csv(out/"output_manifest.csv",index=False)
 bundle=out/"Step16A_review_bundle.zip"
 with zipfile.ZipFile(bundle,"w",compression=zipfile.ZIP_DEFLATED) as z:
  for p in sorted(out.rglob("*")):
   if p.is_file() and p!=bundle:z.write(p,p.relative_to(out).as_posix())
 print("\n=== PHASE II / STEP 16A ===")
 print("Status:",summary["status"])
 print("Queries:",summary.get("completed_queries"),"| Skipped:",summary.get("skipped_queries"),"| Terms:",len(results))
 print("Significant after across-query correction:",summary["significant_all_42"])
 if summary["errors"]:print("Error:",summary["errors"][0])
 print("Upload:",bundle)
 print("Exploratory functional enrichment; no Phase1 access.")
if __name__=="__main__":
 root=Path(__file__).resolve().parents[1]
 paths={k:root/"Results"/folder/stamp/name for k,(folder,stamp,name,_) in SOURCES.items()}
 run(root,paths)
