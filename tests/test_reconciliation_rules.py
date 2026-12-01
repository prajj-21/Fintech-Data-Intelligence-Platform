"""Known-answer tests for the reconciliation engine (each class, tolerance, priority)."""
import pytest

from fintech_platform.reconciliation.engine import MatchingRules, ReconciliationEngine
from helpers import FAILED_CASE, FX, KNOWN_CASES, build


def _run(cases, **rule_kw):
    tx, gw, led, bank = build(cases)
    rules = MatchingRules(**rule_kw)
    return ReconciliationEngine(rules).run(tx, gw, led, bank, FX).set_index("transaction_id")


@pytest.mark.parametrize("case,expected", KNOWN_CASES, ids=[c["id"] for c, _ in KNOWN_CASES])
def test_known_case_classification(case, expected):
    res = _run([c for c, _ in KNOWN_CASES])
    assert res.loc[case["id"], "recon_status"] == expected


def test_failed_payment_outside_reconciliation_universe():
    res = _run([c for c, _ in KNOWN_CASES] + [FAILED_CASE])
    assert "T09" not in res.index


def test_every_result_has_explanation_and_owner():
    res = _run([c for c, _ in KNOWN_CASES])
    assert res["explanation"].str.len().gt(20).all()
    assert res["owner_team"].notna().all()


def test_mismatch_source_attribution():
    res = _run([c for c, _ in KNOWN_CASES])
    assert res.loc["T02", "mismatch_source"] == "LEDGER"
    assert res.loc["T12", "mismatch_source"] == "BANK"
    assert res.loc["T02", "gateway_vs_ledger_diff"] == pytest.approx(-0.50)


def test_percentage_tolerance_is_configurable():
    res = _run([c for c, _ in KNOWN_CASES], amount_tolerance_pct=0.01)  # 1% tolerance
    assert res.loc["T02", "recon_status"] == "MATCHED"            # 0.5% diff now tolerated
    assert res.loc["T12", "recon_status"] == "AMOUNT_MISMATCH"    # 1.0% of 99.99 < 1.00 diff


def test_sla_is_configurable():
    res = _run([c for c, _ in KNOWN_CASES], settlement_sla_days=7)
    assert res.loc["T07", "recon_status"] == "MATCHED"


def test_priority_order_is_configurable_and_secondary_flags_kept():
    default = _run([c for c, _ in KNOWN_CASES])
    assert "DELAYED_SETTLEMENT" in default.loc["T11", "secondary_flags"]
    prio = ["DELAYED_SETTLEMENT", "DUPLICATE", "MISSING_IN_GATEWAY", "MISSING_IN_LEDGER", "MISSING_IN_BANK",
            "AMOUNT_MISMATCH", "MATCHED"]
    res = _run([c for c, _ in KNOWN_CASES], priority=prio)
    assert res.loc["T11", "recon_status"] == "DELAYED_SETTLEMENT"
    assert "DUPLICATE" in res.loc["T11", "secondary_flags"]


def test_invalid_rules_rejected():
    with pytest.raises(ValueError):
        MatchingRules(priority=["MATCHED", "DUPLICATE"]).validate()
    with pytest.raises(ValueError):
        MatchingRules(priority=["NOT_A_STATUS", "MATCHED"]).validate()
    with pytest.raises(ValueError):
        MatchingRules(amount_tolerance_abs=-1).validate()


def test_amount_at_risk():
    res = _run([c for c, _ in KNOWN_CASES])
    assert res.loc["T01", "amount_at_risk_usd"] == 0
    assert res.loc["T05", "amount_at_risk_usd"] == pytest.approx(42.10)
    assert res.loc["T02", "amount_at_risk_usd"] == pytest.approx(0.50)
