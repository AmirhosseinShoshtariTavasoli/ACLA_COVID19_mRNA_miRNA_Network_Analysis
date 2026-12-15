# Cross-Cohort Validation and Structural Robustness of Paired mRNA–miRNA Association Networks in COVID-19

**Private author-review candidate — not approved for public redistribution.**

Authors: Amirhossein Shoshtari Tavasoli, Amirhossein Fathinavid, Pegah Asadi (confirm author list and approval before release).

## Study and scope
Discovery: GSE243219 (GSE243217 / GSE243218), 72 paired subjects; discovery network based on 50 COVID-19 and healthy subjects. External validation: GSE220078 (GSE220076 / GSE220077), 96 COVID-19 subjects without healthy controls. LINCS: GSE92742 and GSE70138. The original Phase I repository is https://github.com/AmirhosseinShoshtariTavasoli/ACLA_COVID19_mRNA_miRNA_Network_Analysis.

This study evaluates cross-cohort association-direction replication, structural robustness, comparative community detection and exploratory biological evidence. It does not establish causal miRNA regulation, clinical prediction, independent case-control DE replication, validated drug efficacy or A-CLA superiority. Negative results are retained.

## Contents
- `phase2/Scripts/`: 43 byte-preserving archived source scripts; not rewritten for portability.
- `results/PhaseII/`: 63 selected numerical outputs; not the complete research archive.
- `provenance/`: checksums, result sources and observed dependency versions.
- `docs/`: workflow scope and release gates.
- `tests/validate_phase2_repository.py`: offline hash verification of the frozen files.

Run `python tests/validate_phase2_repository.py` from the repository root. This verifies file identity, not scientific reproducibility. Scripts require original project inputs, folder conventions, historical settings and stage-specific prerequisites not all included here. Do not execute every script sequentially: failed development attempts and superseded variants are preserved. No full replay was performed. No raw expression matrices, clinical metadata, prior review ZIPs or patient-level module scores are intentionally included. Automated screening does not prove anonymity or redistribution permission.

## Licensing and availability
No license has been assigned pending author and third-party rights review. Data acquisition should use official GEO accessions and original annotation providers under their respective terms. Public release and exact URL/tag are pending.
