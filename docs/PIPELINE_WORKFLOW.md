# Pipeline workflow

Entry points: `python run_demo.py`, `python -m fintech_platform.cli`, the Databricks notebook, or the dashboard's **Re-run pipeline** button. All call `run_pipeline()` in `src/fintech_platform/pipeline/orchestrator.py`.

```mermaid
sequenceDiagram
  participant O as Orchestrator
  participant G as Generator
  participant B as Bronze
  participant S as Silver (Spark|pandas)
  participant R as Recon
  participant A as Anomaly
  participant Q as DQ
  participant D as dbt Gold
  participant I as Insights
  O->>G: raw files missing or --regenerate
  G-->>O: raw files + ground truth + manifest
  O->>B: ingest 8 sources as text + lineage
  O->>S: clean / standardise / dedupe / enrich
  S-->>O: Silver tables + load statistics
  O->>R: three-way match
  O->>A: detectors (uses recon delays)
  O->>Q: 74 rules on Bronze + Silver
  O->>D: dbt build (models + tests) or SQL runner
  O->>I: generate insights from Gold
  O-->>O: write ops.pipeline_runs/steps, atomic publish
```

| # | Step | Layer | Output | Notes |
|---|---|---|---|---|
| 0 | `generate_synthetic_sources` | raw | `data/raw/*` | Only when files are missing or regeneration is requested |
| 1 | `ingest_raw_files` | bronze | in-memory frames | Text-preserving; `_record_hash` = SHA-256 of the raw row |
| 2 | `persist_bronze` | bronze | `bronze.*` | |
| 3 | `clean_standardise_dedupe` | silver | frames + `ops.silver_stats` | Replays removed by hash; key conflicts counted |
| 4 | `persist_silver` | silver | `silver.*` + Parquet + `silver.fx_rates` | |
| 5 | `three_way_reconciliation` | recon | `recon.reconciliation_results`, `_summary`, `matching_rules` | |
| 6 | `anomaly_detection` | analytics | `analytics.anomalies` | |
| 7 | `data_quality_rules` | dq | `dq.rule_results`, `dq.failed_samples` | A crashing rule is recorded as `ERROR`, never stops the run |
| 8 | `dbt_gold_models` | gold | 9 `gold.*` tables | `--gold-runner auto` falls back to the SQL runner if dbt fails or is missing |
| 9 | `business_insights` | gold | `gold.business_insights` | |
| 10 | publish | ops | `ops.pipeline_runs`, `ops.pipeline_steps`, `warehouse/last_run.json` | Built in `fintech_build.duckdb`, then atomically renamed to `fintech.duckdb` |

## Silver transformations

| Problem in raw data | Silver treatment | Traceability |
|---|---|---|
| Status variants (`success`, ` SUCCESS `, `COMPLETED`, `approved`, `DECLINED`, ...) | Mapped via `status_map` in config | `status_raw` kept |
| Unmappable statuses (`???`, `PENDNG`, `ERR_99`) | `status = INVALID`, `status_resolved` from gateway outcome | `status_valid = false`, DQ rule |
| Missing amount in core DB | Filled from the first gateway capture | `amount_imputed = true`, DQ rule |
| Missing merchant category | Filled from merchant master | `merchant_category_imputed = true` |
| Lower-case currency codes | Upper-cased | DQ accepted-values rule |
| Exact replayed rows | Removed by `_record_hash` | `ops.silver_stats.exact_duplicates_removed` |
| Same transaction captured twice (different gateway refs) | **Kept** | Reconciliation `DUPLICATE` |
| Mixed timestamp formats per source | Parsed with explicit per-column formats | `schemas.TS_FORMATS` |

## Error handling and logging

* Structured logs (`HH:MM:SS | LEVEL | module | message`) with a start/finish line and duration per step.
* Each step is recorded with status, duration and error text in `ops.pipeline_steps`; failures re-raise after logging.
* Config validation: unknown reconciliation statuses, negative tolerances or a priority list not ending in `MATCHED` raise `ValueError` before processing.
* Missing raw files raise `FileNotFoundError` with the expected path.
* dbt failure in `auto` mode logs the dbt error and falls back to the SQL runner; in `dbt` mode it fails the run.
