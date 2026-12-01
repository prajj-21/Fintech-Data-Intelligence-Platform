# System design

## 1. Goals and constraints

* Solve the seven business problems in [BUSINESS_PROBLEM.md](BUSINESS_PROBLEM.md) with **deterministic, explainable** logic.
* Run on a standard laptop with **free, open-source** software only; scale out on Spark/Databricks without rewriting logic.
* Be **reproducible** (seeded data, deterministic ordering) and **verifiable** (ground truth for every injected defect).

## 2. Architecture

```mermaid
flowchart TB
  subgraph Raw["Raw zone (data/raw)"]
    R1[customers.csv] & R2[merchants.csv] & R3[transactions.csv] & R4[gateway_records.jsonl] & R5[ledger_records.csv] & R6[bank_settlements.csv] & R7[refunds.csv] & R8[disputes.json]
  end
  Raw --> BZ["Bronze (DuckDB schema bronze)<br/>all columns text, _source_system, _source_file,<br/>_batch_id, _ingested_at, _row_number, _record_hash"]
  BZ --> SE{Silver engine}
  SE -->|engine=spark| SP[PySpark DataFrame API]
  SE -->|engine=pandas| PD[pandas]
  SP & PD --> CT["Silver data contract (schemas.py)<br/>identical columns and dtypes"]
  CT --> SV[(silver schema + Parquet)]
  SV --> RC[Reconciliation engine] --> RR[(recon schema)]
  SV & RR --> AD[Anomaly detector] --> AA[(analytics schema)]
  BZ & SV --> QR[DQ rules engine] --> DQ[(dq schema)]
  SV & RR & AA & DQ --> DBT["dbt-duckdb build<br/>9 models + 15 tests"] --> GD[(gold schema)]
  GD --> IE[Insight engine] --> GD
  GD --> APP[Streamlit app]
  GD -.-> UC[(Unity Catalog Delta)]
```

### Component responsibilities

| Component | Module | Contract |
|---|---|---|
| Synthetic generator | `data_generation/generator.py` | Seeded; writes raw files + `_ground_truth/*.csv` + `manifest.json` with SHA-256 per file |
| Bronze | `pipeline/bronze.py` | Reads CSV/JSONL/JSON as text; adds lineage columns; never modifies values |
| Silver (pandas) | `pipeline/silver.py` | Trim, upper-case codes, parse typed columns with explicit formats, normalise statuses, remove exact replays by record hash, resolve key conflicts, flagged imputation |
| Silver (PySpark) | `pipeline/silver_spark.py` | Same contract with Spark window functions and `create_map` lookups; parity enforced by test |
| Data contract | `pipeline/schemas.py` | Column order and dtypes for every Silver table (`conform()`) |
| Reconciliation | `reconciliation/engine.py` | One row per payment with pairwise outcomes, diffs, status, severity, explanation, owner, action |
| Anomalies | `anomaly/detector.py` | One row per flag with method, observed value, threshold, score, 0-100 risk score, explanation |
| Data quality | `quality/rules.py` | 74 declarative rules; results + up to 200 failing keys per rule |
| Gold | `dbt/models/gold/*.sql`, `pipeline/gold.py` | dbt build; fallback runner renders `ref()`/`source()` and runs the same SQL in dependency order |
| Insights | `insights/engine.py` | 11 rules; observed figures only |
| Orchestrator | `pipeline/orchestrator.py` | Step timing and status in `ops.*`; builds into a staging DB and swaps atomically |
| Dashboard | `app/` | Read-only cached DuckDB queries; auto-bootstrap on first launch |

## 3. Key design decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| **DuckDB** as the local warehouse | SQLite, Postgres | Columnar and fast for analytics, zero server, first-class dbt adapter, reads Parquet. SQLite is row-oriented and has no maintained dbt adapter for this use. |
| **Two Silver engines behind one contract** | Spark only | Spark proves scale-out on Databricks; pandas keeps the demo instant on any laptop. A parity test guarantees they never drift. |
| **dbt for Gold** with a built-in fallback runner | dbt only | dbt gives lineage, tests and docs. Some managed runtimes cannot install dbt, so the same model files are executed by a tiny renderer instead. |
| **Deterministic rules, not ML, for reconciliation** | Fuzzy or probabilistic matching | Finance needs auditable, repeatable outcomes; every decision has a stated reason. |
| **Single outcome per payment by configurable priority**, plus `secondary_flags` | Multi-label outcomes | Operations need one queue item per payment; secondary flags keep the full picture. |
| **Business duplicates kept in Silver** | De-duplicate by transaction ID | A double capture is a real event customers pay for; only exact ingestion replays are removed. |
| **Imputation only with flags** | Drop or silently fill | Nothing disappears; every repair is visible in Silver columns and DQ rules. |
| **Robust statistics** (median/MAD, IQR) | Mean/std z-scores everywhere | Payment amounts are heavy-tailed; robust methods are not distorted by the outliers they hunt for. |
| **Staging DB + atomic swap** | Write in place | A running dashboard holds a read lock; atomic replace lets the pipeline publish without stopping it. |
| **Ground-truth files** from the generator | Manual spot checks | Makes accuracy a measurable, testable number. |

## 4. Reconciliation rules (configurable in `config/settings.yaml`)

* **Universe:** payments that succeeded in the core DB or gateway, or that appear in the ledger or bank.
* **Pairwise comparison** on `match_key` for Gateway↔Ledger, Ledger↔Bank, Gateway↔Bank: `MATCH`, `AMOUNT_DIFF` (|diff| > max(abs tolerance, pct × amount)), `CURRENCY_MISMATCH`, `LEFT_MISSING`, `RIGHT_MISSING`, `BOTH_MISSING`.
* **Outcome** by priority (first true wins): `DUPLICATE` > `MISSING_IN_GATEWAY` > `MISSING_IN_LEDGER` > `MISSING_IN_BANK` > `AMOUNT_MISMATCH` > `DELAYED_SETTLEMENT` (delay > SLA days) > `MATCHED`.
* **Attribution:** for mismatches, the system that disagrees with the other two (`mismatch_source`).
* **Amount at risk (USD):** full value for missing/delayed/duplicate, absolute difference for mismatches.

## 5. Anomaly methods

| Pattern | Method | Default threshold |
|---|---|---|
| Unusually high transaction | Modified z-score of log(amount) within segment × category peer group (fallback: segment) **and** above IQR upper fence | z > 3.5, k = 2.0 |
| Repeated transaction | Same customer, merchant and amount clustered within a time window | ≥ 3 within 15 min |
| Multiple failed payments | Rolling count of failures per customer | ≥ 4 in 24 h |
| Abnormal refund pattern | Refund ratio with minimum count | ≥ 50% and ≥ 3 refunds |
| Unexpected settlement delay | Z-score of delay within each bank, beyond SLA | z > 4 |

Risk score = 50 × score / threshold, capped at 100. All flags carry `review_status = REQUIRES_REVIEW`.

## 6. Repository structure

See the README. Every runtime threshold lives in `config/settings.yaml`; the code contains no business constants.

## 7. Implementation phases

| Phase | Scope | Exit criteria (all met) |
|---|---|---|
| 1. Foundations | Config, logging, warehouse helpers, repository layout | Config loads; schemas created |
| 2. Synthetic data | Customers, merchants, transactions, 4 source systems, refunds, disputes, injected defects, ground truth | 50,000 transactions; identical SHA-256 for the same seed |
| 3. Bronze | Text-preserving ingestion with lineage | All 8 sources landed with metadata |
| 4. Silver | pandas + PySpark engines, contract, dedupe, normalisation, flagged imputation | Parity test passes |
| 5. Reconciliation | Engine, rules, explanations, attribution | 100% agreement with ground truth |
| 6. Anomalies and DQ | 5 detectors, 74 rules | Recall targets met; injected defects caught |
| 7. Gold | dbt project, tests, fallback runner | `dbt build` 24/24; runner output identical |
| 8. Insights and dashboard | Insight engine, 8 Streamlit pages | Every page renders without errors |
| 9. Testing | 60 automated tests | All green locally and in CI |
| 10. Delivery | Databricks notebook + App, Unity Catalog publish, docs, presentation | Notebook dry-run passes end to end |
