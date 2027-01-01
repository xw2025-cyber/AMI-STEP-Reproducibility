# Recovered source stages
This directory contains additional original research source logic and excerpts, not a replacement for the formal analytic implementation in `ami_step/`. The SHA-256 map ties every retained file to its original source. Historical/exploratory extraction variants are preserved as research provenance, **not all were used in R11.22**.
- `sql_templates/`: exact source text with record-literal blocks externalized. The empty comment marker is deliberately not executable; use authorized local bindings produced from the original archived query to restore exact source. No patient rows, identifiers supplied as input, or binding files are distributed.
- `exact_sources/`: selected complete archived scripts for cohort/measurement preparation, benchmark source, or table assembly. Some scripts require local files and create or modify derived tables; review before running in an authorized isolated workspace.
- `excerpts/`: exact benchmark, calculator-check and rendering function blocks. These are not standalone programs.
- `SOURCE_MAP.tsv`: original source and reviewed byte SHA256, with line ranges for excerpts. No claim of a complete runnable pipeline or new statistical analysis is made.
- `RECOVERY_STATUS.json`: verified local archive counts reported by the author's Mac. The remaining historical CI trace dependency is not silently substituted.
