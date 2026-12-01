# Business problem statement

## Context

A fintech company processes thousands of card, UPI, wallet and bank-transfer payments a day for merchants in six currencies. Each payment leaves a footprint in four independent systems:

| System | Owner | What it records | Typical failure |
|---|---|---|---|
| Customer transaction database | Product engineering | What the customer initiated and the status shown to them | Free-text or inconsistent status codes, missing amounts |
| Payment gateway | Payments operations | Authorisation and capture, MDR fee | Retries create double captures; outages drop records |
| Internal ledger | Finance | Merchant payable posted to the general ledger | Posting jobs fail or post wrong amounts |
| Bank settlement | Treasury | Funds actually received, net of bank fees | Late, short or missing settlements |

## Problems

1. **Transactions do not match across systems.** Nobody can say with confidence which payments are fully complete.
2. **Incorrect settlement amounts.** Banks short-settle or ledger postings drift from captured amounts.
3. **Duplicate transactions.** Gateway retries capture the same payment twice; ingestion jobs replay files.
4. **Delayed settlements.** Banks miss the T+2 SLA, delaying merchant payouts and tying up working capital.
5. **Missing records.** A payment exists in one system and not in another.
6. **Suspicious patterns.** Card testing, repeated charges, refund abuse and outsized payments go unnoticed.
7. **Manual reconciliation.** Analysts compare exports in spreadsheets; findings are slow, inconsistent and unauditable.

## Requirements derived from the problems

| ID | Requirement | Delivered by |
|---|---|---|
| R1 | Ingest all sources without altering the originals, with full lineage | Bronze layer |
| R2 | Standardise statuses, types and currencies; remove ingestion replays; never drop bad data silently | Silver layer + DQ rules |
| R3 | Deterministic three-way reconciliation with configurable tolerances, SLA and priority | Reconciliation engine |
| R4 | One explainable outcome per payment, with owner and next action | Exception management model |
| R5 | Explainable anomaly signals, never labelled as confirmed fraud | Anomaly detector |
| R6 | Executive, operational and governance views | Streamlit dashboard |
| R7 | Reproducible, testable, runnable on a laptop with free software | Seeded generator, pytest suite, DuckDB |
| R8 | Scale-out path for production volumes | PySpark engine, Databricks notebook, Delta publishing |

## Success measures used by this project

Because the data is synthetic, success is measured against the generator's **ground truth** rather than claimed business outcomes: reconciliation classification accuracy, anomaly recall on injected patterns, data-quality rules catching every injected defect, and identical results across repeated runs and across the pandas and PySpark engines.
