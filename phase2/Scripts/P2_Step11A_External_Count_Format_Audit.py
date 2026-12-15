"""Phase II Step 11A: read-only external count-table format audit.
No normalization, expression matrices, ID mapping or hypothesis tests.
"""
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone
from collections import Counter
import csv, gzip, hashlib, io, json, math, sys, tarfile, zipfile

ROOT = Path(__file__).resolve().parents[1]
RUN = "20261214T200158_825279Z"
SOURCE = "968ed7bef72dc6be0e6bf5fb2ba8fd66a34565dcf61c29eca911ec00e59d51c1"
SERIES = ("GSE220076", "GSE220077")
MAX_UNCOMPRESSED = 64 * 1024 * 1024

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024*1024), b""):
            h.update(b)
    return h.hexdigest()

def check(condition, message):
    if not condition:
        raise ValueError(message)

def records(z, name):
    return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))))

def load_source():
    p = ROOT/"Results"/"Step10B_External_Archive_Acquisition"/RUN/"Step10B_review_bundle.zip"
    check(digest(p)==SOURCE, "Reviewed Step10B bundle hash mismatch")
    with zipfile.ZipFile(p) as z:
        check(z.testzip() is None, "Source ZIP CRC failed")
        s=json.loads(z.read("step10b_summary.json"))
        a=records(z,"archive_manifest.csv")
        m=records(z,"sample_file_manifest.csv")
    check(not s["errors"] and s["archives_verified"]==2 and s["sample_members_verified"]==192,
          "Step10B QC failed")
    check(len(a)==2 and {r["series"] for r in a}==set(SERIES), "Invalid archive manifest")
    check(len(m)==192 and len({r["gsm"] for r in m})==192, "Sample manifest invalid")
    groups=[]
    for acc in SERIES:
        rows=[r for r in m if r["series"]==acc]
        check(len(rows)==96 and all(len({r[c] for r in rows})==96 for c in
              ("subject_id","gsm","tar_member","expected_member")), "Duplicate or missing samples")
        check(all(r["tar_member"]==r["expected_member"] for r in rows), "Member mismatch")
        groups.append({r["subject_id"] for r in rows})
    check(groups[0]==groups[1], "Subject pairing mismatch")
    return a,m

def split(line, delim):
    if delim=="whitespace":
        return line.split()
    return next(csv.reader([line], delimiter=delim, strict=True))

def num(s):
    try:
        x=float(s)
        return x if math.isfinite(x) else None
    except (ValueError, OverflowError):
        return None

def inspect(raw):
    # Read full inner gzip: gzip CRC and truncation checks happen on decompression.
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as g:
        buf=g.read(MAX_UNCOMPRESSED+1)
    check(len(buf)<=MAX_UNCOMPRESSED, "Decompressed file exceeds audit limit")
    lines=buf.decode("utf-8-sig",errors="strict").splitlines()
    comments=[l for l in lines if l.lstrip().startswith("#")]
    content=[l for l in lines if l.strip() and not l.lstrip().startswith("#")]
    check(len(content)>=2, "Insufficient noncomment rows")
    probe=content[:min(30,len(content))]
    candidates=[]
    for d in ("\t",",",";","whitespace"):
        try:
            widths=Counter(len(split(l,d)) for l in probe)
            width,freq=widths.most_common(1)[0]
            if width>1:
                candidates.append((freq/len(probe),d,width))
        except csv.Error:
            continue
    check(bool(candidates),"No recognizable multi-column delimiter")
    # Prefer explicit delimiters on ties, preserving tabs over generic whitespace.
    _,delim,width=max(candidates,key=lambda v:v[0])
    rows=[split(l,delim) for l in content]
    widths=Counter(map(len,rows))
    check(len(widths)==1, f"Ragged rows: {dict(widths)}")
    check(width<=100,"Unexpected wide table")
    # Header inference is deliberately provisional. Counts are not assigned to columns.
    first,second=rows[:2]
    transition=[j for j in range(width) if num(first[j]) is None and num(second[j]) is not None]
    header_likely=bool(transition)
    body=rows[1:] if header_likely else rows
    check(bool(body),"No candidate data rows")
    ids=[r[0].strip() for r in body]
    colstats=[]
    for j in range(width):
        vals=[r[j].strip() for r in body]
        numbers=[num(v) for v in vals]
        finite=[v for v in numbers if v is not None]
        colstats.append(dict(column=j+1,header=first[j] if header_likely else "",
            rows=len(vals),blank=sum(not v for v in vals),numeric=len(finite),
            nonnegative=sum(v>=0 for v in finite),
            integer=sum(v.is_integer() for v in finite),
            unique=len(set(vals))))
    info=dict(uncompressed_bytes=len(buf),lines=len(lines),comment_lines=len(comments),
              noncomment_rows=len(rows),columns=width,delimiter=repr(delim),
              header_likely=header_likely,first_row=json.dumps(first,ensure_ascii=False),
              candidate_data_rows=len(body),first_col_unique=len(set(ids)),
              first_col_duplicates=len(ids)-len(set(ids)),first_col_blank=sum(not x for x in ids))
    preview={"comments":comments[:3],"first_rows":rows[:5]}
    return info,colstats,set(ids),preview

def write_csv(path, rows):
    if not rows:
        return
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)

def main():
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out=ROOT/"Results"/"Step11A_External_Count_Format_Audit"/stamp
    out.mkdir(parents=True,exist_ok=False)
    audits=[]; columns=[]; errors=[]; archive_checks=[]; summaries={}; previews={}
    try:
        archives,members=load_source()
        for acc in SERIES:
            a=next(r for r in archives if r["series"]==acc)
            path=(ROOT/a["local_path"]).resolve()
            check(path.is_relative_to((ROOT/"Data"/"GSE220078"/"opaque_archives").resolve()),
                  "Archive outside permitted acquisition directory")
            check(path.stat().st_size==int(a["bytes"]) and digest(path)==a["sha256"],
                  f"Archive size or hash mismatch: {acc}")
            expected={r["tar_member"]:r for r in members if r["series"]==acc}
            sets=[]; schemas=Counter(); seen=set()
            with tarfile.open(path,"r:") as t:
                for item in t:
                    q=PurePosixPath(item.name)
                    check(not q.is_absolute() and ".." not in q.parts and "\\" not in item.name,
                          "Unsafe tar path")
                    if item.isdir(): continue
                    check(item.isfile() and item.name in expected and item.name not in seen,
                          f"Unexpected tar member: {item.name}")
                    seen.add(item.name)
                    r=expected[item.name]
                    check(item.size==int(r["member_bytes"]),f"Member size mismatch: {item.name}")
                    prefix={k:r[k] for k in ("series","subject_id","gsm","tar_member")}
                    try:
                        with t.extractfile(item) as f:
                            raw=f.read()
                        info,stats,ids,preview=inspect(raw)
                        audits.append({**prefix,"member_sha256":hashlib.sha256(raw).hexdigest(),**info})
                        columns.extend({**prefix,**c} for c in stats)
                        sets.append(ids)
                        schema=(info["delimiter"],info["columns"],info["header_likely"])
                        schemas[schema]+=1
                        key=f"{acc}:{schema}"
                        if key not in previews:
                            previews[key]={**prefix,**preview}
                    except Exception as e:
                        errors.append(f"{acc}/{r['gsm']}: {e}")
            check(seen==set(expected),f"Missing members: {acc}")
            archive_checks.append({"series":acc,"sha256":a["sha256"],"members":len(seen)})
            summaries[acc]=dict(parsed=len(sets),schema_counts={str(k):v for k,v in schemas.items()},
                provisional_first_column_union=len(set.union(*sets)) if sets else 0,
                provisional_first_column_intersection=len(set.intersection(*sets)) if sets else 0,
                candidate_row_count_distribution=dict(Counter(r["candidate_data_rows"] for r in audits if r["series"]==acc)),
                samples_with_first_col_duplicates=sum(r["first_col_duplicates"]>0 for r in audits if r["series"]==acc))
            print(f"{acc}: {len(sets)}/96 parsed; schemas={dict(schemas)}",flush=True)
    except Exception as e:
        errors.append(str(e))
    passed=not errors and len(audits)==192 and len(archive_checks)==2
    write_csv(out/"count_table_audit.csv",audits)
    write_csv(out/"column_profiles.csv",columns)
    (out/"schema_previews.json").write_text(json.dumps(previews,indent=2,ensure_ascii=False),encoding="utf-8")
    summary=dict(step="P2-Step11A",status="FORMAT_AUDIT_COMPLETE_REVIEW_REQUIRED" if passed else "FORMAT_AUDIT_BLOCKED",
        source_bundle_sha256=SOURCE,script_sha256=digest(Path(__file__)),archive_checks=archive_checks,
        parsed_samples=len(audits),series=summaries,errors=errors,
        limitations=["Header inference and first-column IDs are provisional, not validated biological identifiers.",
                     "Column statistics do not identify the correct count column or count unit.",
                     "No filtering, normalization, mapping, association or clinical analysis."])
    (out/"step11a_summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    bundle=out/"Step11A_review_bundle.zip"
    with zipfile.ZipFile(bundle,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.iterdir()):
            if p!=bundle and p.is_file(): z.write(p,p.name)
    print("\n=== PHASE II / STEP 11A ===")
    print("Status:",summary["status"])
    print(f"Archives rechecked: {len(archive_checks)}/2 | Tables parsed: {len(audits)}/192")
    for acc,s in summaries.items(): print(acc,s)
    for e in errors: print("ERROR:",e)
    print("Upload:",bundle)
    print("Format audit only. No Phase1 access.")
    return 0 if passed else 1

if __name__=="__main__":
    sys.exit(main())
