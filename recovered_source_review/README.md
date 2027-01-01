# Additional analysis sources

This directory contains archived research source code, including historical and exploratory versions. Consult the manuscript and source maps to identify the R11.22 specifications.

| Directory or file | Contents |
|---|---|
| `sql_templates/` | SQL templates with record-level literal blocks excluded; restore them with authorized local bindings before execution. |
| `exact_sources/` | Complete selected scripts for cohort preparation, benchmark calculations and table assembly. |
| `excerpts/` | Original benchmark, calculator and rendering functions. |
| `SOURCE_MAP.tsv` | Original and retained-file SHA-256 hashes and excerpt line ranges. |
| `RECOVERY_STATUS.json` | Local archive verification counts and outstanding reproduction checks. |

The original `AMI_STEP_V26_TARGETED_CI_RESOLVE.py` is included for the targeted fixed-prediction confidence-interval analysis. It requires authorized local inputs and historical reference tables. Source identity is verified; numerical reproduction has not been rerun.
