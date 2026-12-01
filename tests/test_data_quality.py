"""Data-quality rules and Silver standardisation."""
import pandas as pd
import pytest

from fintech_platform.pipeline.silver import build_status_lookup, normalize_status
from fintech_platform.quality.rules import quality_score, run_quality


def test_status_normalisation(small_cfg):
    lookup = build_status_lookup(small_cfg["status_map"])
    raw = pd.Series(["SUCCESS", " success ", "Completed", "approved", "DECLINED", "fail", "???", "PENDNG", None, ""])
    assert normalize_status(raw, lookup).tolist() == ["SUCCESS", "SUCCESS", "SUCCESS", "SUCCESS", "FAILED", "FAILED",
                                                      "INVALID", "INVALID", "INVALID", "INVALID"]


def _rule(wh, table, column, check):
    return wh.execute("select * from dq.rule_results where table_name=? and column_name=? and check_type=?",
                      [table, column, check]).df().iloc[0]


def test_invalid_status_rule_counts_injected_records(wh, truth):
    r = _rule(wh, "transactions", "status", "ACCEPTED_VALUES")
    assert r.failed_records == len(truth["invalid_status"])
    assert r.status == "FAIL"


def test_invalid_status_resolved_from_gateway(wh, truth):
    inv = truth["invalid_status"]
    tx = wh.execute("select transaction_id, status_resolved from silver.transactions").df()
    m = inv.merge(tx, on="transaction_id")
    resolved = m[m.status_resolved != "UNKNOWN"]
    assert (resolved.true_status == resolved.status_resolved).all()


def test_null_amount_rule_and_imputation(wh, truth):
    r = _rule(wh, "transactions", "amount", "NOT_NULL")
    assert r.failed_records == len(truth["null_amount"])
    imputed = wh.execute("select count(*) from silver.transactions where amount_imputed").fetchone()[0]
    assert 0 < imputed <= len(truth["null_amount"])


def test_schema_and_referential_rules_pass_on_clean_contract(wh):
    df = wh.execute("select * from dq.rule_results where check_type in ('SCHEMA','REFERENTIAL','UNIQUE')").df()
    assert (df.status == "PASS").all(), df[df.status != "PASS"]


def test_schema_rule_detects_missing_column(pipeline_run, small_cfg):
    from fintech_platform.pipeline.bronze import ingest
    from fintech_platform.pipeline.silver import run_silver_pandas
    bronze = ingest(pipeline_run["paths"].raw, "t", pd.Timestamp("2026-01-01"))
    silver, _ = run_silver_pandas(bronze, small_cfg)
    bronze["ledger_records"] = bronze["ledger_records"].drop(columns=["currency"])
    res, samples = run_quality(bronze, silver, small_cfg, pd.Timestamp("2026-01-01"))
    row = res[(res.table_name == "ledger_records") & (res.check_type == "SCHEMA")].iloc[0]
    assert row.status == "FAIL" and row.failed_records == 1
    assert "currency" in samples[samples.rule_id == row.rule_id].record_key.tolist()


def test_quality_score_weighting():
    df = pd.DataFrame({"severity": ["ERROR", "WARN"], "pass_rate": [1.0, 0.7]})
    assert quality_score(df) == pytest.approx((2 * 1.0 + 0.7) / 3)
