"""Verify Phase II frozen file identity only; no scientific analysis."""
import csv, hashlib, sys
from pathlib import Path
root = Path(__file__).resolve().parent.parent
with (root/'provenance/phase2/frozen_files.csv').open(encoding='utf-8-sig', newline='') as f:
    rows = list(csv.DictReader(f))
failed = []
for r in rows:
    p = (root/r['path']).resolve()
    p.relative_to(root)
    if not p.is_file() or p.stat().st_size != int(r['bytes']):
        failed.append(r['path']); continue
    with p.open('rb') as f:
        h = hashlib.file_digest(f, 'sha256').hexdigest()
    if h != r['sha256']: failed.append(r['path'])
print(f'Checks: {len(rows)} | Passed: {len(rows)-len(failed)} | Failed: {len(failed)}')
for name in failed: print('FAIL:',name)
sys.exit(1 if failed or len(rows)!=106 else 0)
