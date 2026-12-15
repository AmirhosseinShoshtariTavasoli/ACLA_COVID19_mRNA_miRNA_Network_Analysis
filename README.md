# ACLA COVID-19 mRNA–miRNA Network Analysis

**Phase I and Phase II research archive — author-approved Phase II release.**

This repository accompanies the unpublished manuscript *Cross-Cohort Validation and Structural Robustness of Paired mRNA–miRNA Association Networks in COVID-19* and preserves the original Phase I research. It provides archived source code, selected numerical results and provenance for an independent-cohort assessment of paired whole-blood mRNA–miRNA associations.

## Study design and data

| Cohort | GEO accession | Paired subjects | Analytical role |
| --- | --- | ---: | --- |
| Discovery | [GSE243219](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE243219) ([mRNA: GSE243217](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE243217), [miRNA: GSE243218](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE243218)) | 72 | 35 COVID-19, 22 sepsis and 15 healthy subjects; primary association network uses 50 COVID-19/healthy subjects |
| External validation | [GSE220078](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE220078) ([mRNA: GSE220076](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE220076), [miRNA: GSE220077](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE220077)) | 96 | COVID-19 only; association-direction validation, not independent case–control differential-expression replication |

Additional perturbation context uses LINCS [GSE92742](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE92742) and [GSE70138](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE70138). Obtain original datasets and annotations from their providers under the applicable terms.

## Key findings

| Result | Archived finding |
| --- | --- |
| Discovery network | 4,508 nodes and 11,531 stable cross-modal associations |
| Historical A-CLA partition | 8 communities; modularity Q = 0.502269; exact partition recovered in a current-environment compatibility replay (ARI = 1.0) |
| Community detection comparison | Conventional methods achieved higher modularity; signed-method experiments did not demonstrate robust transfer to sparse discovery-scale graphs |
| Structural null analysis | 199 degree-preserving null graphs; both tested structural statistics had Holm-adjusted p = 0.01, conditional on the null design |
| External directional concordance | 6,442 of 8,968 eligible associations (71.8%) |
| Directional replication with multiplicity correction | 3,092 BH-significant and 1,923 BY-significant associations in the primary external model |
| Conservative replication core | 1,916 associations; 407 also satisfied the additional discovery-resampling stability criterion |
| Module replication | 12 of 38 overlapping module definitions supported by both approximate null procedures; exploratory localization, not 12 independent discoveries |
| ICU association | No Holm-significant module among 38 tested definitions; clinical prediction was not established |

The counts above refer to different, sometimes overlapping evidence criteria. They are not independent discoveries and must not be added together. See the [scientific claim ledger](results/PhaseII/Step20/scientific_claim_ledger.csv), [primary external results](results/PhaseII/Step12A/primary_edge_results.csv), [replication core summary](results/PhaseII/Step15B/evidence_summary.csv) and [module null tests](results/PhaseII/Step13B/module_null_tests.csv).

Phase II also includes comparative community detection, signed-method diagnostics, structural nulls, paired resampling, exploratory disease-context and regulatory analyses, enrichment, LINCS perturbation context and VDGEI weight sensitivity. Negative findings are retained. The results do not establish clinical prediction, causal miRNA regulation, drug efficacy, or A-CLA superiority. Pharmacological and enrichment findings remain exploratory.

## Repository contents and versions

| Path | Contents |
| --- | --- |
| `src/`, `config/`, `legacy/`, `expriments/` | Historical Phase I executable lineage, settings and development records (original spelling retained) |
| `phase2/Scripts/` | 43 byte-preserving archival source scripts, including unsuccessful and superseded attempts |
| `results/PhaseII/` | 63 selected numerical files, not a complete output archive |
| `provenance/phase2/` | Frozen SHA-256 hashes, source map and observed dependencies |
| `phase2/requirements-observed.txt` | Observed Phase II dependencies, not a complete historical lockfile |
| `docs/phase2/` | [Overview](docs/phase2/README.md), [workflow](docs/phase2/WORKFLOW.md), and [release and verification record](docs/phase2/RELEASE_GATES.md) |
| `tests/` | Phase I and Phase II integrity validators |

- [v1.0-phase1](https://github.com/AmirhosseinShoshtariTavasoli/ACLA_COVID19_mRNA_miRNA_Network_Analysis/tree/v1.0-phase1) — preserved original Phase I research (commit `7135087`).
- [v2.0-phase2](https://github.com/AmirhosseinShoshtariTavasoli/ACLA_COVID19_mRNA_miRNA_Network_Analysis/tree/v2.0-phase2) — integrated Phase II research snapshot (commit `195b107`).
- [main](https://github.com/AmirhosseinShoshtariTavasoli/ACLA_COVID19_mRNA_miRNA_Network_Analysis/tree/main) — integrated archive with subsequent documentation corrections. The research snapshot tags are not moved when documentation is updated.

## Integrity verification and reproducibility

From the repository root in Windows PowerShell, with Python 3.12 available:

```powershell
py -3.12 tests/validate_repository.py
py -3.12 tests/validate_phase2_repository.py
```

The Phase I validator checks the recovered historical source identities; the Phase II validator checks the 106 frozen files (43 scripts and 63 numerical files) against their recorded sizes and SHA-256 hashes. These checks verify file identity, not full scientific reproduction.

The scripts intentionally retain the original project path conventions and require additional stage-specific inputs, settings and dependencies; failed or superseded attempts are included. Do not execute every script sequentially. No full end-to-end pipeline replay was performed. Raw expression matrices and private review archives are not included. See the [workflow documentation](docs/phase2/WORKFLOW.md) and [release and verification record](docs/phase2/RELEASE_GATES.md).

## Citation

Please cite the versioned research archive and, where relevant, the accompanying manuscript and the original A-CLA method. Machine-readable citations are provided in [CITATION.cff](CITATION.cff) and [CITATION.bib](CITATION.bib). The root CFF is the canonical citation metadata for the expanded archive.

**Research archive:** Shoshtari Tavasoli A, Fathinavid A, Asadi P. ACLA COVID-19 mRNA–miRNA Network Analysis: Phase I and Phase II research archive. Version v2.0-phase2. GitHub; 2026. [Versioned research snapshot](https://github.com/AmirhosseinShoshtariTavasoli/ACLA_COVID19_mRNA_miRNA_Network_Analysis/tree/v2.0-phase2).

**Accompanying manuscript (unpublished):** Shoshtari Tavasoli A, Fathinavid A, Asadi P. Cross-Cohort Validation and Structural Robustness of Paired mRNA–miRNA Association Networks in COVID-19. Unpublished manuscript; 2026. No journal publication or DOI is claimed for this manuscript.

**Original A-CLA method:** Fathinavid A, Shoshtari Tavasoli A. A-CLA: A novel adaptive cellular learning automata approach for uncovering communities in complex networks. *Computer Networks*. 2026;278:112103. [DOI: 10.1016/j.comnet.2026.112103](https://doi.org/10.1016/j.comnet.2026.112103).

## License and redistribution

The existing [MIT license](LICENSE) is retained unchanged and applies to original repository code within its stated scope. Third-party datasets, databases, software and externally authored material remain subject to their own terms. The authors have confirmed approval of the repository scope and redistribution of the selected materials. This approval does not authorize redistribution of additional source datasets, patient-level records or private archives.

## Historical Phase I documentation

The original Phase I README is reproduced below without changing its content. Its statements refer to the historical Phase I workflow; current citation and version information is given above. The original directory spelling `expriments/` is retained to preserve historical paths.

<details>
<summary>Expand the original Phase I README</summary>

# ACLA_COVID19_mRNA_miRNA_Network_Analysis

Reproducibility package for the manuscript **“Paired mRNA–miRNA Network Analysis with A-CLA Reveals Cross-Modal Communities and Evidence-Prioritized Drug Candidates in COVID-19.”**

## Overview

This repository contains the executable and provenance code available for the paired whole-blood mRNA–miRNA analysis of GEO SuperSeries **GSE243219**. The workflow uses paired mRNA (**GSE243217**) and miRNA (**GSE243218**) data from 72 subjects: 35 COVID-19, 22 sepsis, and 15 healthy controls.

The primary analysis proceeds from processed GEO matrices through filtering, TMM normalization, differential expression, disease-adjusted partial Spearman association, paired disease-stratified bootstrap stability filtering, miRNA-target evidence annotation, network construction, topology-only A-CLA community detection, and post-community biological interpretation.

The final manuscript network contains **4,508 nodes** (4,467 mRNAs and 41 miRNAs) and **11,531 stable cross-modal associations**, including 1,978 independently target-supported associations. The final topology-only A-CLA analysis resolved **8 communities** with global modularity **Q = 0.5023**.

## Data

Raw or processed GEO source files are not redistributed here. Download them from NCBI GEO:

- GSE243219 — SuperSeries
- GSE243217 — mRNA subseries
- GSE243218 — miRNA subseries

See `data/README.md` and `docs/DATA_AVAILABILITY.md`.

## Repository structure

- `src/` — accepted executable lineage available in the project archive, organized by analysis stage.
- `config/` — frozen/prespecified analysis parameters and database versions used in the manuscript.
- `data/` — data-acquisition instructions only; no GEO expression matrices are redistributed.
- `results/` — expected manuscript-scale summary values and guidance for generated outputs.
- `provenance/` — source inventory, SHA-256 manifest, and the authoritative D10 method/reporting record.
- `docs/` — workflow, reproducibility notes, code/data availability, and manual GitHub upload instructions.
- `tests/` — repository-integrity validator.
- `legacy/` — notes on excluded superseded/diagnostic branches.
- `experiments/` — notes on the prospectively evaluated but rejected signed A-CLA branch.

## Core workflow

1. Acquire and verify GSE243217/GSE243218 processed files.
2. Reconcile the 72 paired subjects and mature-miRNA identities.
3. Apply the prespecified expression filter and TMM normalization.
4. Fit the InMoose/edgepy quasi-likelihood differential-expression models.
5. Define the primary COV_vs_H feature universe (8,505 mRNAs; 41 mature miRNAs).
6. Estimate disease-adjusted partial Spearman associations in the 50 COVID-19/healthy subjects.
7. Apply 500 disease-stratified paired bootstrap replicates and retain stable associations.
8. Add DIANA-TarBase v9 / TargetScanHuman 8.0 / miRDB 6.0 evidence as annotations.
9. Construct the final signed bipartite network.
10. Apply the published A-CLA implementation to an all-edge topology-only projection.
11. Restore signed/regulatory semantics after community assignment and perform post-hoc characterization.
12. Perform enrichment and literature contextualization from the frozen community results.
13. Conduct the final drug–gene validation and VDGEI ranking as a documented interactive evidence-synthesis step; no local VDGEI program was executed.

Detailed parameters are in `config/analysis_parameters.yaml`.

## Important reproducibility note

The repository preserves the executed D0–D9 lineage and the recovered authoritative D10H–D10U source files from the original `09_ACLA` project directory. The exact publication-provenanced A-CLA source and the frozen D10I execution wrapper used for D10J are included byte-for-byte, with their executed SHA-256 hashes documented in `provenance/AUTHORITATIVE_D10_LINEAGE.md`.

The final communities were generated by the **original published A-CLA** on an unweighted all-association topology projection; the prospectively evaluated Signed A-CLA branch was not used for the biological partition. Signed-method development code is retained separately under `experiments/signed_acla_development/`. Superseded late-D10 corrections are retained under `legacy/d10_superseded_code/`.

D10V was a deterministic reporting stage and the recovered final D10V folder did not contain a standalone executable source file. Its PASS status, source/provenance maps, and reporting documentation are preserved under `provenance/d10_authoritative_runs/D10V/`.

The manuscript's final **VDGEI** scores were not produced by an executed local script. They were derived during an interactive AI-assisted evidence-review process using the prespecified scoring rubric documented in `src/11_drug_prioritization/README.md`. The repository therefore documents the rubric and provenance but deliberately does not fabricate an executable scoring program. Likewise, no dedicated manuscript figure-generation script was executed in the recovered project; figures were assembled from frozen analysis/reporting outputs, so `src/12_figures/` documents that limitation rather than supplying reconstructed plotting code.

## Environment

The executed workflow was Windows/PowerShell + Python. The project explicitly validated:

- Python 3.12.3
- InMoose 0.9.1

Other Python dependencies used by the included scripts are listed in `requirements.txt`. Where an exact version could not be recovered from the available archive, the package name is left unpinned rather than inventing a version.

## Reproducibility

The preserved source scripts intentionally retain their executed-stage logic and provenance checks. Some scripts contain assumptions about the original Windows project directory layout. Do not silently edit the archived source if exact provenance is required; instead adapt paths in a copy or wrapper and document the change.

Validate the package with:

```bash
python tests/validate_repository.py
```

## Citation

If you use this code, cite the accompanying manuscript and the original A-CLA method:

> Fathinavid A, Shoshtari Tavasoli A. A-CLA: A novel adaptive cellular learning automata approach for uncovering communities in complex networks. *Computer Networks*. 2026;278:112103. https://doi.org/10.1016/j.comnet.2026.112103

The manuscript-specific citation can be added to `CITATION.cff` after acceptance or preprint publication.

## License

See `LICENSE`. Third-party datasets, databases, and software retain their original licenses and terms.


</details>
