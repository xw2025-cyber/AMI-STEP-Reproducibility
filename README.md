# AMI-STEP — R11.22 source review

Research on cumulative in-hospital mortality during days 1–7 after ICU transfer in adult patients with acute myocardial infarction.

**Private staging snapshot, not a complete public reproducibility release.** This repository contains recovered statistical source excerpts and selected SQL from the archived AMI-STEP research. It does not contain clinical records, predictions at patient level, model parameter files, database credentials or the manuscript. The original research code and frozen R11.22 outputs remain unchanged in the local archive.

## Analysis map

| Component | Recovered implementation |
| --- | --- |
| Person-day expansion, preprocessing, elastic-net fitting, cumulative competing-risk prediction | `ami_step/trainer.py`, `candidate_ml.py`, `portable_prediction.py` |
| Seven algorithms and mean daily Brier selection | `candidate_ml.py`, `candidate_extended.py`, `elastic_net_selection.py` |
| Fixed-prediction external evaluation, calibration, decision curves, hospital-level estimates | `external_evaluation.py`, `algorithm_metrics.py`, `en8_and_probability.py` |
| Fixed review capacity and threshold comparisons | `capacity.py` |
| Clinical subgroups | `subgroups.py` |
| Earlier cutoffs, secondary outcomes and landmark analyses | `early_prediction.py`, `secondary.py`, `landmark.py`, `multistate.py` |
| Individual and global attribution | `shapley.py`, `shapley_seven_days.py`, `shapley_en8.py` |
| SQL excerpts for derived cohort export, predictor preparation and ECG/echo characterization | `sql/` |

The source excerpts preserve historical defaults and signatures. These are not necessarily the locked model settings: for the formal EN27 and EN8 use inverse penalty strength C=0.15 and L1 mixing proportion 0.25, with the corresponding frozen feature order and preprocessing. Do not use historical defaults as the final specification. Time is represented in hours, with 7 daily horizons; competing outcome classes are 0 (continued hospitalization / event-free), 1 (death), 3 (live discharge). The final manuscript is the authority for analysis definitions and interpretation. `SOURCE_MAP.tsv` records each extracted block's original source hash, review-copy hash, and line range. Functions are extracted without algorithmic edits; the seven-day SHAP module additionally imports its original helper and seed from the companion module.

## Setup and use

Python 3 with NumPy, pandas, SciPy, scikit-learn and threadpoolctl; XGBoost, LightGBM and CatBoost are needed for the corresponding candidate estimators. Versions in the original research environment must be verified before a formal reproduction. `requirements.txt` is a dependency list, **not** a historical environment lock. Run `python -m unittest discover -s tests` from the repository root for a synthetic, data-free smoke test. This does not reproduce or re-estimate study results.

The selected SQL relies on locally derived tables and authorized database schemas (MIMIC-IV 3.1 and eICU-CRD 2.0); some historical preparation files create or modify derived tables. Review SQL before use in an authorized separate database. These files are not a complete raw-data-to-analysis extract. No restricted data are included. Researchers must obtain their own credentialed access under the databases' terms.

For the actual analysis sequence, the original archive contains cohort construction and harmonization, patient-grouped nested cross-validation in MIMIC-IV, mean D1–D7 Brier selection, full MIMIC-IV fits and eICU-CRD evaluation. The staging code does not include every orchestration script, exact fold assignments, frozen coefficients or all extraction dependencies. It cannot independently regenerate every R11.22 table and figure. The source excerpts cover analytic operations; exact release lineage still requires connecting them to the complete archived inputs and outputs.

## Release checks remaining

- Some original SQL includes embedded record-level values and must not be published as-is. Local exact-roundtrip templates are available for 131 queries; the screened templates in the repository exclude the original literal blocks.
- Source version metadata describes earlier external-evaluation exposure while the final fit and selection records identify MIMIC-IV. This requires author verification of what was available and whether it influenced development, and consistency between the manuscript and release documentation. The extracted code does not establish absence of earlier external evaluation or influence.
- Link the exact formal analysis scripts, dependencies and graph-generation inputs to the frozen manuscript before declaring an end-to-end reproducible archive. Do not change the clinical data or numerical results during this check.
- Public release requires checking database terms and any code ownership/licensing with the authors. No license has been assigned in this staging snapshot.

## Expanded R11.22 source staging (2027-01-01)

The expansion adds exact recovered blocks for paired seven-algorithm comparisons, the reviewed SOFA ranking analysis, calibration updating, review-capacity and hospital transport calculations, cardiovascular subgroup definitions, earlier/later death timing, multistate sensitivity, admission-era grouping, ECG/echo summaries, and D1–D7 SHAP aggregation. These are source-recovery excerpts with source hashes and line ranges, not evidence of a complete runtime or final adoption. See `SOURCE_MAP.tsv` and `REPRODUCTION_MAP.tsv`. Private clinical data, original prediction arrays, and SQL containing embedded cohort rows are deliberately not included. A separate local-only recovery procedure checks the frozen outputs and the original archives, externalizes supported SQL literal blocks into local-only bindings, and records remaining gaps without running any research analysis.

## Archived figure and table assembly

The recovered rendering and assembly scripts under `figure_sources/` and `table_sources/` retain their original source bytes. See `RENDER_SOURCE_MAP.tsv` for SHA256 identity. They are historical source stages, not evidence that every final figure and table is computationally regenerated. R11.22's 154 frozen file hashes have been verified on the author's Mac. All 568 targeted source-object candidates are located; 131 SQL literal-block splits have exact local reconstruction checks. All 1,905 tracked pinned source/dependency associations match the expected SHA256. The final historical CI trace dependency, `AMI_STEP_V26_TARGETED_CI_RESOLVE.py`, was recovered as the exact original file and is preserved under `recovered_source_review/exact_sources/`. The script requires authorized private inputs and historical reference tables; it was not re-executed during recovery. Clinical source data and original literal values stay local. 

## Additional source archive (R11.22)

The latest recovery adds 88 SQL query templates, 24 selected complete sources, and 14 selected exact function excerpts under `recovered_source_review/`. These are archived stages rather than a new model version. Review and restore templates locally with authorized inputs; no record literal blocks are distributed. See the source map and recovery status in that directory. A numerical raw-data-to-final-output run and a historical environment lock remain unverified. No study analysis was run during source recovery.
