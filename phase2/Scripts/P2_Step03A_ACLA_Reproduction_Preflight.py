"""Phase II Step 03A: read-only recovery of historical A-CLA execution evidence.
Run from Phase2 using Python 3.12. Does not import or execute archived code.
"""
import csv
import hashlib
import importlib.metadata as md
import io
import json
import platform
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SELECTED = [('GSE243219_NEW_PROJECT/09_ACLA/D10G_D5_MECHANISTIC_FAILURE_LOCALIZATION_20260906_165707/D10G_D5_MECHANISM_SUPPORT.csv',
  'd84ca41ac18c96acc941e4ae517be426fdffda90a2d56d6525ac8bb823ca2413'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10G_D5_MECHANISTIC_FAILURE_LOCALIZATION_20260906_165707/D10G_D5_RESULT.json',
  '0a34833ea11dbd513588e9832511f471b68f1f92d1fb27ed908faef4068350f0'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10G_PROSPECTIVE_METHOD_ACCEPTANCE_20260906_160624/D10G_ACCEPTANCE_GATE_RESULTS.csv',
  '9337960a3498ce435da0ce18065f05d24d0d271771c5c1a14b235b5b45122996'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10G_PROSPECTIVE_METHOD_ACCEPTANCE_20260906_160624/D10G_ACCEPTANCE_POLICY.md',
  '2662a7e3f62fd0bf9b246e20e033ffd22608387d7f2942bbe04f3d40c5322150'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10H_R2_CORRECTED_ORIGINAL_ACLA_RECONCILIATION_TOPOLOGY_FREEZE_20260906_180940/A-CLA.02.01.Modularity.PUBLICATION_PROVENANCE_COPY.py',
  'ee3c3b735ba6593d5a6af155e599403e697f498b290dc75a39ff0e3ab90b07de'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10H_R2_CORRECTED_ORIGINAL_ACLA_RECONCILIATION_TOPOLOGY_FREEZE_20260906_180940/D10H_ORIGINAL_ACLA_METHOD_SPECIFICATION.md',
  '6ee3e010bfeed28c9fff7db1b348ddf52968d29fa826a3dc2346d0ad685cbfbb'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10H_R2_CORRECTED_ORIGINAL_ACLA_RECONCILIATION_TOPOLOGY_FREEZE_20260906_180940/D10H_PSEUDOCODE_CODE_RECONCILIATION.csv',
  '873b9c21e8aea3c93bde79fd1dd8e7ca65546ca68790f35c00cef1d59412e53b'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10I_ORIGINAL_ACLA_PARAMETER_ENVIRONMENT_FREEZE_20260906_222323/D10I_ENVIRONMENT_AUDIT.csv',
  '52a1fcc07457731f1a4d55cf63c5f4de68c2ffd15a5edd0c9aff6548de15665d'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10I_ORIGINAL_ACLA_PARAMETER_ENVIRONMENT_FREEZE_20260906_222323/D10I_EXECUTION_CONTRACT.md',
  'dcd9a495db48a8a8e597b0fe79b40eea5f1de7afa933257f0311c31b62823dcb'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10I_ORIGINAL_ACLA_PARAMETER_ENVIRONMENT_FREEZE_20260906_222323/D10I_FROZEN_EXECUTION_WRAPPER.py',
  '794e5564de1cea41a172692cb95f70199563128c2e01beae8c4fd7ed4f58a5a5'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10I_ORIGINAL_ACLA_PARAMETER_ENVIRONMENT_FREEZE_20260906_222323/D10I_PARAMETER_FREEZE.csv',
  '78caf3692cd05a42f96d06164f7ebdea0b7494a4d5c6b0f41d2c97d53027117a'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10I_ORIGINAL_ACLA_PARAMETER_ENVIRONMENT_FREEZE_20260906_222323/D10I_REPRODUCIBILITY_POLICY.txt',
  '34fe13bfecda828415d846cd4c838135cb9d0691ce68a39c4b87536f5d932e49'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10J_ORIGINAL_ACLA_PROSPECTIVE_EXECUTION_20260906_223806/D10J_EXECUTION_STDOUT.txt',
  'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'),
 ('GSE243219_NEW_PROJECT/09_ACLA/D10J_ORIGINAL_ACLA_PROSPECTIVE_EXECUTION_20260906_223806/D10J_TECHNICAL_SUMMARY.json',
  'd3fb803643700a72e0103142a5ac4223b5974b78820677aee80287b329396fb9')]

PACKAGES = ("numpy", "pandas", "scipy", "networkx", "python-louvain",
            "scikit-learn", "igraph", "leidenalg", "infomap", "pip")

def run(phase2, selected=SELECTED):
    archive = (phase2.parent / "phase1").resolve()
    if not archive.is_dir():
        archive = (phase2.parent / "phas1").resolve()
    if not archive.is_dir() or archive == phase2.resolve():
        raise SystemExit("Phase1 archive not found.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    output = phase2 / "Results" / "Step03A_ACLA_Reproduction_Preflight" / stamp
    if output.resolve().is_relative_to(archive):
        raise SystemExit("Refusing to write inside Phase1.")
    output.mkdir(parents=True, exist_ok=False)
    records, payloads = [], []
    for rel, expected in selected:
        record = {"relative_path": rel, "expected_sha256": expected,
                  "observed_sha256": "", "status": "ERROR", "error": ""}
        try:
            src = (archive / rel).resolve(strict=True)
            if not src.is_relative_to(archive) or not src.is_file():
                raise ValueError("Not a regular archive file within Phase1")
            if src.stat().st_size > 50 * 1024 * 1024:
                raise ValueError("Unexpectedly large review artifact")
            content = src.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            record["observed_sha256"] = digest
            record["status"] = "MATCH" if digest == expected else "MISMATCH"
            if digest == expected:
                payloads.append(("historical/" + rel, content))
        except (OSError, ValueError) as exc:
            record["error"] = str(exc)
        records.append(record)
    versions = {}
    for package in PACKAGES:
        try:
            versions[package] = md.version(package)
        except md.PackageNotFoundError:
            versions[package] = None
    environment = {"python": sys.version, "executable": sys.executable,
                   "platform": platform.platform(), "packages": versions,
                   "note": "Current interpreter only; historical versions must be compared separately."}
    matched = sum(r["status"] == "MATCH" for r in records)
    summary = {"step": "P2-Step03A", "archive": str(archive), "utc": stamp,
               "status": "PREFLIGHT_READY_FOR_REVIEW" if matched == len(selected) else "BLOCKED_HASH_OR_FILE_ERROR",
               "selected": len(selected), "hash_matches": matched,
               "archive_write_operations": 0, "algorithm_runs": 0,
               "historical_environment_comparison": "PENDING_REVIEW"}
    manifest = io.StringIO(newline="")
    writer = csv.DictWriter(manifest, fieldnames=list(records[0]))
    writer.writeheader()
    writer.writerows(records)
    reports = {"historical_artifact_checks.csv": manifest.getvalue(),
               "current_python_environment.json": json.dumps(environment, indent=2),
               "step03a_summary.json": json.dumps(summary, indent=2)}
    for name, content in reports.items():
        (output / name).write_text(content, encoding="utf-8")
    bundle = output / "Step03A_review_bundle.zip"
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, content in reports.items():
            z.writestr(name, content)
        for name, content in payloads:
            z.writestr(name, content)
    print("\n=== PHASE II / STEP 03A ===")
    print("Status:", summary["status"])
    print(f"Historical artifacts verified: {matched}/{len(selected)}")
    print("Python:", platform.python_version())
    print("Upload:", bundle)
    print("No archived code executed. No new algorithm runs.")
    return 0 if matched == len(selected) else 1

if __name__ == "__main__":
    sys.exit(run(Path(__file__).resolve().parent.parent))
