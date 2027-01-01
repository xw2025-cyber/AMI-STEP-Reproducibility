# AMI-STEP

Analysis code for the prediction of cumulative in-hospital mortality during days 1–7 after ICU transfer in adults with acute myocardial infarction.

The repository accompanies manuscript R11.22 and contains statistical source code, selected SQL queries, and figure and table assembly scripts. Patient-level data and predictions, model parameter files and database credentials are not included.

## Analysis map

| Component | Source files |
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

## Setup and data access

The analyses use Python 3. Install the listed dependencies with `pip install -r requirements.txt`. The dependency list does not pin the original software versions. Run the synthetic smoke tests with:

```bash
python -m unittest discover -s tests
```

MIMIC-IV 3.1 and eICU-CRD 2.0 are available to credentialed researchers through [PhysioNet](https://physionet.org/), subject to the applicable data use agreements. The SQL queries depend on the corresponding database schemas and locally derived tables. Review table creation and modification commands before running them.

## Figures, tables and source provenance

- `figure_sources/` and `table_sources/`: archived figure and table assembly code.
- `recovered_source_review/`: additional source stages, SQL templates and original function excerpts, including the targeted confidence-interval procedure.
- `SOURCE_MAP.tsv`, `RENDER_SOURCE_MAP.tsv` and `REPRODUCTION_MAP.tsv`: source hashes, line ranges and analysis mappings.

The archived source versions include historical and exploratory variants. The manuscript defines the formal outcomes and model settings. Source metadata records earlier external-evaluation exposure; the final fit and selection records identify MIMIC-IV. The extent and role of any earlier external results require author verification.

All 1,905 tracked source/dependency associations and 154 frozen R11.22 files were matched to their recorded hashes in the local archive. A complete raw-data-to-final-output run has not been verified. The repository does not include all extraction dependencies, orchestration scripts, exact fold assignments or frozen coefficients. The screened SQL templates use local bindings for record-level literals. Original data and bindings remain local. No public release license has been assigned.
