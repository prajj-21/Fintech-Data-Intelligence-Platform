"""Explainable anomaly detection: unit maths and recall on injected patterns."""
import numpy as np
import pandas as pd
import pytest

from fintech_platform.anomaly.detector import AnomalyDetector, iqr_bounds, modified_zscore


def test_modified_zscore_known_values():
    s = pd.Series([10, 11, 12, 13, 14, 100], dtype=float)
    z = modified_zscore(s)
    assert z.iloc[-1] > 3.5 and (z.iloc[:-1].abs() < 3.5).all()
    assert (modified_zscore(pd.Series([5.0] * 10)) == 0).all()  # MAD = 0 guard


def test_iqr_bounds():
    lo, hi = iqr_bounds(pd.Series(np.arange(1, 101, dtype=float)), 1.5)
    assert lo == pytest.approx(25.75 - 1.5 * 49.5) and hi == pytest.approx(75.25 + 1.5 * 49.5)


def test_repeated_rule_unit(small_cfg):
    t0 = pd.Timestamp("2026-01-05 10:00")
    tx = pd.DataFrame({"transaction_id": ["a", "b", "c", "d"], "customer_id": "C1", "merchant_id": "M1",
                       "amount": 25.0, "currency": "USD", "status_resolved": "SUCCESS",
                       "created_at": [t0, t0 + pd.Timedelta(minutes=2), t0 + pd.Timedelta(minutes=5),
                                      t0 + pd.Timedelta(hours=5)]})
    out = AnomalyDetector(small_cfg).repeated(tx)
    assert set(out.transaction_id) == {"a", "b", "c"}  # 'd' is outside the window


def test_flags_are_never_labelled_fraud(wh):
    a = wh.execute("select explanation, review_status from analytics.anomalies").df()
    assert (a.review_status == "REQUIRES_REVIEW").all()
    assert a.explanation.str.contains("not a confirmed fraud finding").all()


def test_recall_on_injected_patterns(wh, truth):
    an = wh.execute("select anomaly_type, transaction_id, customer_id from analytics.anomalies").df()
    pat = truth["anomaly_patterns"]
    rep = set(pat.query("pattern=='REPEATED'").transaction_id)
    assert len(rep & set(an.query("anomaly_type=='REPEATED_TRANSACTION'").transaction_id)) / len(rep) == 1.0
    fb = set(pat.query("pattern=='FAILED_BURST'").customer_id)
    assert len(fb & set(an.query("anomaly_type=='MULTIPLE_FAILED_PAYMENTS'").customer_id)) / len(fb) == 1.0
    ar = set(truth["abnormal_refund_customers"].customer_id)
    assert len(ar & set(an.query("anomaly_type=='ABNORMAL_REFUND_PATTERN'").customer_id)) / len(ar) >= 0.8
    hv = set(pat.query("pattern=='HIGH_VALUE'").transaction_id)
    assert len(hv & set(an.query("anomaly_type=='UNUSUALLY_HIGH_TRANSACTION'").transaction_id)) / len(hv) >= 0.6


def test_risk_scores_bounded(wh):
    lo, hi = wh.execute("select min(risk_score), max(risk_score) from analytics.anomalies").fetchone()
    assert 0 <= lo and hi <= 100
