# Testing

```bash
python -m pytest            # all 60 tests (Spark tests auto-skip without Java/PySpark)
python -m pytest -m "not spark"
```

Last full run in the build environment: **60 passed** (Python 3.12, PySpark 3.5.3, dbt-duckdb 1.8.4).

## Strategy

1. **Known-answer unit tests** on hand-built records (`tests/helpers.py`) where the correct output is obvious.
2. **Ground-truth tests**: a session fixture runs the full pipeline on a small seeded dataset (3,000 transactions); the generator's `_ground_truth` files say exactly what was injected.
3. **Identity tests**: Gold aggregates must equal Silver detail; revenue must equal MDR minus cost.
4. **Equivalence tests**: PySpark vs pandas Silver, dbt vs SQL runner Gold, run 1 vs run 2.

## Test inventory

| File | Requirement | What it proves |
|---|---|---|
| `test_reconciliation_rules.py` | Reconciliation accuracy | 12 known cases (table below), failed payments excluded, explanations present, mismatch attribution, configurable % tolerance, SLA and priority, invalid rules rejected, amount at risk |
| `test_reconciliation_accuracy.py` | Reconciliation accuracy | 100% agreement with ground truth; all 7 classes exercised; per-class precision and recall = 1.0 |
| `test_missing_detection.py` | Missing transactions | Each missing case and its pairwise outcomes; bank-only record handled; counts equal injected; outstanding-settlement KPI = missing-in-bank value |
| `test_duplicates.py` | Duplicate detection | Replayed rows removed and counted exactly; Silver keys unique; double captures preserved and flagged; dedupe keeps first occurrence; duplicates do not inflate revenue |
| `test_data_quality.py` | DQ rules | Status normalisation table; invalid-status and null-amount rules count exactly the injected records; resolution from gateway is correct; schema rule detects a dropped column; score weighting |
| `test_financial_aggregation.py` | Financial aggregation | Daily totals = Silver; revenue identity; USD conversion; refund totals; KPI consistency; recon roll-up |
| `test_anomaly_detection.py` | Anomalies | Modified z-score and IQR maths; repeated-window rule; never labelled fraud; recall on injected patterns; bounded risk score |
| `test_repeatability.py` | Pipeline repeatability | Same seed gives identical file hashes, different seed differs; two full runs give identical recon, anomaly, Gold and insight tables |
| `test_spark_parity.py` | Engine parity | Every Silver table identical between PySpark and pandas |
| `test_gold_dbt.py` | Gold | Jinja rendering; `dbt build` output identical to the SQL runner |
| `test_databricks_publish.py` | Delivery | Target validation, null-safe typing, publishing to a Spark catalog |

## Known reconciliation test cases

| Case | Setup | Expected |
|---|---|---|
| T01 | All three systems agree | MATCHED |
| T02 | Ledger 100.50 vs 100.00 | AMOUNT_MISMATCH (source LEDGER) |
| T03 | No gateway record | MISSING_IN_GATEWAY |
| T04 | No ledger entry | MISSING_IN_LEDGER |
| T05 | No bank settlement | MISSING_IN_BANK |
| T06 | Two gateway captures | DUPLICATE |
| T07 | Settled T+5 (SLA 2) | DELAYED_SETTLEMENT |
| T08 | Bank 10.005 vs 10.00 | MATCHED (within 0.01 tolerance) |
| T09 | Failed payment, no ledger/bank | Not reconciled |
| T10 | Bank currency EUR vs USD | AMOUNT_MISMATCH |
| T11 | Duplicate and delayed | DUPLICATE, secondary flag DELAYED_SETTLEMENT |
| T12 | Bank 98.99 vs 99.99 | AMOUNT_MISMATCH (source BANK) |
| T13 | Settled exactly T+2 | MATCHED |

## Continuous integration

`.github/workflows/ci.yml` installs Java 17 and PySpark, runs the full suite and a pipeline smoke test on every push.
