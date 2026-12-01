# FinTech Data Intelligence Platform

**Three-way payment reconciliation, explainable risk monitoring and data-quality governance, built on a Medallion architecture with PySpark, dbt and DuckDB, and running end-to-end on a laptop or on Databricks.**

![Python](https://img.shields.io/badge/python-3.10%20to%203.12-14213D) ![PySpark](https://img.shields.io/badge/PySpark-3.5-0F766E) ![dbt](https://img.shields.io/badge/dbt--duckdb-1.8-0F766E) ![DuckDB](https://img.shields.io/badge/DuckDB-1.1-14213D) ![Streamlit](https://img.shields.io/badge/Streamlit-1.40-14213D) ![tests](https://img.shields.io/badge/tests-60%20passing-0F766E) ![license](https://img.shields.io/badge/license-MIT-5B6B82)

![Executive overview](docs/screenshots/overview.png)

## Demo

▶️ **85-second walkthrough:** executive overview, reconciliation investigation, anomaly review, financial analytics and data quality checks. Data is synthetic, generated with known injected issues.

https://github.com/user-attachments/assets/02e8441b-065b-4b98-a84d-134f36510ca4

## The problem

A payments company moves money through four systems that never fully agree: the **payment gateway** captures the charge, the **internal ledger** books it, the **bank** settles it days later, and the **customer transaction database** records what the customer saw. Finance teams reconcile these by hand in spreadsheets. Mismatched amounts, double captures, late or missing settlements and suspicious behaviour are found late, if at all. See [docs/BUSINESS_PROBLEM.md](docs/BUSINESS_PROBLEM.md).

## What this platform does

| Capability | How |
|---|---|
| Ingest four source systems as-is | **Bronze**: CSV, JSON-lines and JSON landed as text with source, batch, timestamp and record hash |
| Clean and standardise | **Silver** on **PySpark** or pandas (identical output, proven by a parity test): status normalisation, ingestion-replay de-duplication, typed schemas, flagged imputation |
| Reconcile three ways | Deterministic engine comparing Gateway↔Ledger, Ledger↔Bank and Gateway↔Bank with configurable tolerance, SLA and priority; every result carries a plain-English explanation, owner team and next step |
| Detect risk signals | Modified z-score, IQR fences, z-score and business rules for high-value, repeated, failed-burst, refund-abuse and settlement-delay patterns, always labelled *requires review*, never "fraud" |
| Govern data quality | 74 declarative rules (schema, type casting, nulls, duplicates, uniqueness, accepted values, referential integrity, financial logic, timeliness) with failing-record samples |
| Serve analytics | **Gold**: 9 **dbt-duckdb** models with 15 dbt tests (and a built-in runner that executes the same SQL when dbt is unavailable) |
| Explain the business impact | Rule-based insight engine that reports only observed figures |
| Operate | 8-page Streamlit dashboard; Databricks notebook; Databricks App manifest; Delta / Unity Catalog publishing |

## Results on the reference dataset

Seed 42, 50,000 synthetic transactions with known injected issues. These figures describe what the platform detected in synthetic data. They are not claims about any real business.

| Measure | Result |
|---|---|
| Reconcilable transactions | 45,605 |
| Auto-matched | 95.30% (2,143 exceptions, USD 200.8K at risk) |
| Reconciliation accuracy vs ground truth | **100%** on every one of the 7 outcome classes |
| Anomaly recall on injected patterns | 100% repeated, 100% failed bursts, 100% high value, 19/20 refund abuse |
| Data quality | 74 rules: 65 pass, 7 warn, 2 fail (both are injected defects) |
| End-to-end runtime | ≈ 13 s single machine (pandas engine); ≈ 1 min with local PySpark |

Full generated report: [docs/BUSINESS_IMPACT_REPORT.md](docs/BUSINESS_IMPACT_REPORT.md).

## Quick start (local)

```bash
git clone https://github.com/prajj-21/Fintech-Data-Intelligence-Platform.git
cd Fintech-Data-Intelligence-Platform
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run_demo.py                                    # builds everything, opens http://localhost:8501
```

Optional PySpark engine (needs Java 11 or 17): `pip install -r requirements-spark.txt` then `python run_demo.py --engine spark`.

Run the tests with `python -m pytest`. More options are in [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Run on Databricks

1. **Workspace → Git folder → Add repo** with your GitHub URL (or import the zip).
2. Open `databricks/01_run_platform_on_databricks.py`, attach Serverless or a DBR 14.3+ cluster, **Run all**. It uses the PySpark engine, checks accuracy against ground truth and can publish all tables to Unity Catalog as Delta.
3. **Compute → Apps → Create app → Custom**, point it at the repo folder. `app.yaml` starts the dashboard, which builds its own data on first launch.

Step-by-step with a screenshot checklist: [docs/DATABRICKS_GUIDE.md](docs/DATABRICKS_GUIDE.md).

## Architecture

```mermaid
flowchart LR
  subgraph SRC[Source systems]
    A[Customer txn DB<br/>CSV] 
    B[Payment gateway<br/>JSON lines]
    C[Internal ledger<br/>CSV]
    D[Bank settlement<br/>CSV]
    E[Disputes<br/>JSON]
  end
  SRC --> BR[BRONZE<br/>raw text + lineage]
  BR --> SV[SILVER<br/>PySpark or pandas<br/>clean, dedupe, validate]
  SV --> RE[Reconciliation engine]
  SV --> AN[Anomaly detection]
  SV --> DQ[Data quality rules]
  RE --> AN
  SV & RE & AN & DQ --> GD[GOLD<br/>dbt-duckdb models + tests]
  GD --> IN[Insight engine]
  GD & IN --> UI[Streamlit dashboard]
  GD -.optional.-> UC[(Unity Catalog<br/>Delta tables)]
```

Design rationale, component contracts and implementation phases: [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md). Data model and ER diagram: [docs/DATA_MODEL.md](docs/DATA_MODEL.md). Pipeline steps: [docs/PIPELINE_WORKFLOW.md](docs/PIPELINE_WORKFLOW.md).

## Dashboard

| | |
|---|---|
| ![Reconciliation center](docs/screenshots/reconciliation.png) | ![Anomaly monitoring](docs/screenshots/anomalies.png) |
| **Reconciliation center**: outcomes, pairwise comparison matrix, exception queue, side-by-side investigation | **Anomaly monitoring**: risk scores, timeline, evidence and customer history per flag |
| ![Financial analytics](docs/screenshots/financial.png) | ![Data quality center](docs/screenshots/quality.png) |
| **Financial analytics**: GMV, MDR and net revenue, take rate, refunds, bank SLA, success rates | **Data quality center**: score, rule outcomes, failing records, schema validation |

The other pages are the Executive overview, Transaction explorer (filter, inspect lineage, export), Business insights and Pipeline & lineage.

## Repository structure

```
├── app/                      Streamlit dashboard (main.py, theme.py, data_access.py, views/)
├── config/settings.yaml      every threshold, tolerance, rate and mapping in one place
├── data/sample/              small committed sample of the raw source files
├── databricks/               Databricks notebook (PySpark engine + Unity Catalog publish)
├── dbt/                      dbt-duckdb project: sources, 9 Gold models, schema tests
├── docs/                     design, data model, dictionary, guides, report, presentation, screenshots
├── scripts/                  doc generators and sample-data builder
├── src/fintech_platform/
│   ├── data_generation/      reproducible synthetic data + ground truth
│   ├── pipeline/             bronze.py, silver.py, silver_spark.py, schemas.py, gold.py, orchestrator.py
│   ├── reconciliation/       three-way matching engine
│   ├── anomaly/              explainable detectors
│   ├── quality/              data-quality rules engine
│   ├── insights/             rule-based insight engine
│   └── databricks_utils.py   Delta / Unity Catalog publisher
├── tests/                    60 pytest tests incl. known-answer cases and Spark parity
├── app.yaml                  Databricks Apps manifest
├── run_demo.py               one-command demo
└── Makefile                  shortcuts (make demo, make test, make spark, ...)
```

## Testing

60 automated tests cover reconciliation accuracy (12 hand-built known-answer cases plus full ground-truth comparison), duplicate detection, data-quality rules, financial aggregation identities, missing-transaction detection, anomaly maths and recall, pipeline repeatability, PySpark/pandas parity, dbt/SQL-runner equivalence and Unity Catalog publishing. See [docs/TESTING.md](docs/TESTING.md).

## Documentation

| Document | Purpose |
|---|---|
| [BUSINESS_PROBLEM.md](docs/BUSINESS_PROBLEM.md) | Business context and requirements |
| [SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md) | Architecture, decisions, implementation phases |
| [DATA_MODEL.md](docs/DATA_MODEL.md) | ER diagram and layer model |
| [DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md) | Every table and column (generated) |
| [PIPELINE_WORKFLOW.md](docs/PIPELINE_WORKFLOW.md) | Step-by-step pipeline behaviour |
| [INSTALLATION.md](docs/INSTALLATION.md) | Local setup and troubleshooting |
| [DATABRICKS_GUIDE.md](docs/DATABRICKS_GUIDE.md) | Databricks notebook + App deployment |
| [TESTING.md](docs/TESTING.md) | Test strategy and known test cases |
| [BUSINESS_IMPACT_REPORT.md](docs/BUSINESS_IMPACT_REPORT.md) | Findings from the reference run (generated) |
| [EXECUTIVE_PRESENTATION.md](docs/EXECUTIVE_PRESENTATION.md) | 7-slide deck (Marp; exports to PPTX/PDF) |

## Technology

Python · pandas · PySpark · DuckDB · dbt Core + dbt-duckdb · Streamlit · Plotly · Faker · PyYAML · pytest. Everything is free and open source. No paid cloud service, API or LLM is required.

## License

MIT. Data is entirely synthetic; names and companies are generated by Faker.
