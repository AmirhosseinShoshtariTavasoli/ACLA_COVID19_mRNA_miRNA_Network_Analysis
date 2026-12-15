"""Phase II Step 10B: acquire external count archives without expression analysis."""
import csv
import hashlib
import io
import json
import re
import sys
import tarfile
import time
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
SERIES = ("GSE220076", "GSE220077")
EXPECTED = {'GSE220076': '4f2c5f51059e6ff84b3c71fee5004622203d190aba52c881b686f00e31764765', 'GSE220077': '31000443e859d8ba36742c2e2f69e16ca78c8faaee10090f03a48364feec65b1', 'GSE243217': '1b7efcedb0d89e791e2eb0743d51717c6e68e4e0c650c8612187ac5f04e81f75', 'GSE243218': '3c141a7fc0a6cb7f00831d900189e33276d73073e83e5db19f36001fc02e5a53'}
# All four metadata checksums are verified against the Step 10A summary below.
SOURCE_RUN = "20261214T195840_121344Z"
MAX_BYTES = 2 * 1024**3

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def https_geo(url):
    u = urlparse(url)
    if u.scheme not in ("ftp", "https") or u.hostname != "ftp.ncbi.nlm.nih.gov" or not u.path.startswith("/geo/") or u.query or u.fragment:
        raise ValueError(f"Unexpected GEO URL: {url}")
    return "https://ftp.ncbi.nlm.nih.gov" + u.path

def get_source():
    path = ROOT / "Results" / "Step10A_External_Cohort_Metadata_Audit" / SOURCE_RUN / "Step10A_review_bundle.zip"
    if not path.is_file():
        raise FileNotFoundError(f"Missing reviewed Step10A bundle: {path}")
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            raise ValueError("Invalid source ZIP CRC")
        summary = json.loads(z.read("step10a_summary.json"))
        for acc, rec in summary["series"].items():
            actual = hashlib.sha256(z.read(acc + "_metadata_header.txt")).hexdigest()
            if actual != rec["header_sha256"]:
                raise ValueError(f"Metadata hash mismatch: {acc}")
        if {a:r["header_sha256"] for a,r in summary["series"].items()} != EXPECTED:
            raise ValueError("Unexpected Step10A metadata version")
        if summary["errors"] or summary["discovery_gsm_overlap"] or summary["pairing"]["pairs"] != 96:
            raise ValueError("Source metadata QC failed")
        pairs = list(csv.DictReader(io.StringIO(z.read("paired_subjects.csv").decode("utf-8-sig"))))
        samples = json.loads(z.read("sample_metadata.json"))
    if len(pairs) != 96 or any(len({r[c] for r in pairs}) != 96 for c in ("subject_id","mrna_gsm","mirna_gsm")):
        raise ValueError("Pairing not one-to-one")
    files = {}
    manifest = []
    for acc, col in zip(SERIES, ("mrna_gsm","mirna_gsm")):
        subset = [r for r in samples if r["series"] == acc]
        if len(subset) != 96 or {r["gsm"] for r in subset} != {p[col] for p in pairs}:
            raise ValueError(f"Metadata/pair mismatch: {acc}")
        subj = {p[col]:p["subject_id"] for p in pairs}
        for r in subset:
            urls = r["metadata"]["!Sample_supplementary_file_1"]
            if len(urls) != 1:
                raise ValueError(f"Unexpected supplementary-file count: {r['gsm']}")
            url = https_geo(urls[0])
            name = PurePosixPath(urlparse(url).path).name
            if not name.startswith(r["gsm"]+"_") or not name.endswith(".gz"):
                raise ValueError(f"Unexpected supplementary filename: {name}")
            manifest.append(dict(series=acc, subject_id=subj[r["gsm"]], gsm=r["gsm"], expected_member=name, sample_url=url))
        urls = [v for row in summary["series"][acc]["series_metadata"]["!Series_supplementary_file"] for v in row]
        if len(urls) != 1:
            raise ValueError(f"Unexpected archive count: {acc}")
        files[acc] = https_geo(urls[0])
        if PurePosixPath(urlparse(files[acc]).path).name != acc+"_RAW.tar":
            raise ValueError("Unexpected archive name")
    return path, files, manifest

def download(url, target):
    # No implicit reuse: this is a new, timestamped acquisition.
    partial = target.with_suffix(target.suffix + ".part")
    for attempt in range(1,4):
        try:
            n = 0
            req = urllib.request.Request(url, headers={"User-Agent":"Phase2-research-GEO-acquisition/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r, partial.open("wb") as w:
                final = https_geo(r.geturl())
                if final != url:
                    raise ValueError(f"Unexpected redirect {final}")
                length = r.headers.get("Content-Length")
                if length and int(length)>MAX_BYTES:
                    raise ValueError("Archive exceeds acquisition size limit")
                while True:
                    b = r.read(1024*1024)
                    if not b:
                        break
                    n += len(b)
                    if n > MAX_BYTES:
                        raise ValueError("Archive exceeds acquisition size limit")
                    w.write(b)
                if length and n != int(length):
                    raise IOError(f"Truncated response: {n} vs {length}")
                if not n:
                    raise IOError("Empty response")
            partial.replace(target)
            return
        except Exception as e:
            partial.unlink(missing_ok=True)
            print(f"Download attempt {attempt}/3 failed: {e}", flush=True)
            if attempt == 3:
                raise
            time.sleep(attempt*2)

def audit_tar(path, expected):
    # Inspect member names and sizes only; do not extract or decompress count tables.
    actual = {}
    with tarfile.open(path, "r:") as t:
        for item in t:
            p = PurePosixPath(item.name)
            if p.is_absolute() or ".." in p.parts or "\\" in item.name:
                raise ValueError(f"Unsafe archive path: {item.name}")
            if item.isdir():
                continue
            if not item.isfile() or item.size <= 0:
                raise ValueError(f"Unexpected archive member: {item.name}")
            if p.name in actual:
                raise ValueError(f"Duplicate archive basename: {p.name}")
            if item.offset_data + item.size > path.stat().st_size:
                raise ValueError(f"Truncated archive member: {p.name}")
            actual[p.name] = (item.name,item.size)
    missing = sorted(set(expected)-set(actual))
    extra = sorted(set(actual)-set(expected))
    if missing or extra:
        raise ValueError(f"Member mismatch: missing={missing}, extra={extra}")
    return actual

def write_csv(path, rows):
    if not rows:
        raise ValueError(f"Empty report: {path}")
    with path.open("w", newline="", encoding="utf-8") as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def main():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out = ROOT/"Results"/"Step10B_External_Archive_Acquisition"/stamp
    data = ROOT/"Data"/"GSE220078"/"opaque_archives"/stamp
    out.mkdir(parents=True, exist_ok=False)
    data.mkdir(parents=True, exist_ok=False)
    records, members, errors = [], [], []
    source_hash = None
    try:
        source, files, manifest = get_source()
        source_hash = digest(source)
        for acc in SERIES:
            print(f"{acc}: downloading GEO count archive...", flush=True)
            path = data/(acc+"_RAW.tar")
            download(files[acc], path)
            rows = [r for r in manifest if r["series"]==acc]
            actual = audit_tar(path, [r["expected_member"] for r in rows])
            for r in rows:
                name,size=actual[r["expected_member"]]
                members.append({**r,"tar_member":name,"member_bytes":size})
            records.append(dict(series=acc,url=files[acc],local_path=path.relative_to(ROOT).as_posix(),bytes=path.stat().st_size,sha256=digest(path),members=len(actual)))
            print(f"{acc}: {len(actual)}/96 expected members; SHA-256 recorded", flush=True)
    except Exception as exc:
        errors.append(str(exc))
    passed = not errors and len(records)==2 and len(members)==192
    if records:
        write_csv(out/"archive_manifest.csv",records)
    if members:
        write_csv(out/"sample_file_manifest.csv",members)
    summary = dict(step="P2-Step10B",status="OPAQUE_ACQUISITION_COMPLETE_REVIEW_REQUIRED" if passed else "ACQUISITION_BLOCKED",source_bundle_sha256=source_hash,script_sha256=digest(Path(__file__)),archives_verified=len(records),sample_members_verified=len(members),errors=errors,expression_parsed=False,phase1_access=False,limitations=["SHA-256 establishes local snapshot identity, not a match to a remote published digest.","Archive headers and file membership verified; inner gzip streams and expression-table contents not yet validated."])
    (out/"step10b_summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    bundle=out/"Step10B_review_bundle.zip"
    with zipfile.ZipFile(bundle,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.iterdir()):
            if f != bundle and f.is_file():
                z.write(f,f.name)
    print("\n=== PHASE II / STEP 10B ===")
    print("Status:",summary["status"])
    print(f"Archives: {len(records)}/2 | Sample members: {len(members)}/192")
    for e in errors:
        print("ERROR:",e)
    print("Upload:",bundle)
    print("No count tables parsed. No Phase1 access.")
    return 0 if passed else 1

if __name__=="__main__":
    sys.exit(main())
