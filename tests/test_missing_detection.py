"""Missing-transaction detection across each pair of systems."""
from fintech_platform.reconciliation.engine import MatchingRules, ReconciliationEngine
from helpers import FX, build


def _res(cases):
    return ReconciliationEngine(MatchingRules()).run(*build(cases), FX).set_index("transaction_id")


def test_missing_in_each_system_detected_with_pairwise_outcomes():
    r = _res([{"id": "A", "amount": 10.0, "gw": None}, {"id": "B", "amount": 10.0, "ledger": None},
              {"id": "C", "amount": 10.0, "bank": None}])
    assert r.loc["A", "recon_status"] == "MISSING_IN_GATEWAY"
    assert r.loc["A", "gateway_vs_ledger"] == "LEFT_MISSING"
    assert r.loc["B", "recon_status"] == "MISSING_IN_LEDGER"
    assert r.loc["B", "gateway_vs_ledger"] == "RIGHT_MISSING" and r.loc["B", "ledger_vs_bank"] == "LEFT_MISSING"
    assert r.loc["C", "recon_status"] == "MISSING_IN_BANK"
    assert r.loc["C", "ledger_vs_bank"] == "RIGHT_MISSING"


def test_record_present_only_in_bank_is_still_reconciled():
    r = _res([{"id": "D", "amount": 12.0, "core_status": "FAILED", "gw": None, "ledger": None}])
    assert r.loc["D", "recon_status"] == "MISSING_IN_GATEWAY"
    assert r.loc["D", "gateway_vs_ledger"] == "BOTH_MISSING"


def test_missing_counts_match_injected(wh, truth):
    t = truth["reconciliation"]
    for status in ("MISSING_IN_GATEWAY", "MISSING_IN_LEDGER", "MISSING_IN_BANK"):
        got = wh.execute("select count(*) from recon.reconciliation_results where recon_status = ?", [status]).fetchone()[0]
        assert got == (t.expected_status == status).sum() > 0


def test_outstanding_settlement_kpi_equals_missing_in_bank_value(wh):
    kpi = wh.execute("select outstanding_settlement_usd from gold.gold_kpi_overview").fetchone()[0]
    direct = wh.execute("select round(sum(reference_amount_usd),2) from recon.reconciliation_results "
                        "where recon_status='MISSING_IN_BANK'").fetchone()[0]
    assert kpi == direct
