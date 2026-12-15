# Phase II release and verification record

## Confirmed release conditions

- Repository owner confirmed coauthor approval and redistribution permission for the selected Phase II materials.
- The original Phase I research is preserved at `v1.0-phase1` (commit `71350877c173505dbab68f1b61b5f15f3022f65f`).
- The integrated Phase II research snapshot was pushed to the existing repository as `v2.0-phase2` (commit `195b107a83eb94734b82093b157e3af415923237`); the remote tags were confirmed by `git ls-remote --tags origin`.
- Before publication, the Phase I repository validator and both historical executed-source hashes passed. Phase II file identity verification passed 106/106 checks (43 archived scripts and 63 selected numerical files).
- Automated screening reported no scan errors; its single email-like flag was a Python matrix-multiplication expression. Screening was heuristic and does not prove anonymity or exhaustive absence of sensitive content.

## Continuing limitations and responsibilities

- This is an archival reproducibility package, not an independently replayed end-to-end pipeline. Additional stage-specific inputs, settings, dependencies and historical project paths are required. No full replay was performed.
- The original license is retained; third-party GEO, LINCS, annotation and software materials remain subject to their respective terms. Do not extend the approved redistribution scope without further review.
- Keep raw local data, patient-level records, full private audit archives and review bundles outside the public repository. Retain the original Phase I and complete private research archives unchanged.
- Confirm manuscript-specific journal requirements and citation metadata before submission. The study is not represented as an accepted publication.
- Verify the updated repository from a fresh clone and confirm logged-out access before finalizing the manuscript code-availability statement. A successful Git push and remote-tag listing do not alone establish anonymous access or independent scientific reproduction.

Repository: https://github.com/AmirhosseinShoshtariTavasoli/ACLA_COVID19_mRNA_miRNA_Network_Analysis
