"""Gold aggregates reconcile back to Silver detail."""
import pytest


def test_daily_summary_totals_equal_silver(wh):
    g = wh.execute("select sum(total_transactions), sum(successful_transactions), sum(processed_value_usd) "
                   "from gold.gold_daily_transaction_summary").fetchone()
    s = wh.execute("select count(*), count(*) filter (where status_resolved='SUCCESS'), "
                   "sum(amount_usd) filter (where status_resolved='SUCCESS') from silver.transactions").fetchone()
    assert g[0] == s[0] and g[1] == s[1]
    assert g[2] == pytest.approx(s[2], abs=1.0)


def test_revenue_identity(wh):
    r = wh.execute("select sum(mdr_revenue_usd), sum(processing_cost_usd), sum(net_revenue_usd), sum(gmv_usd) "
                   "from gold.gold_revenue_analysis").fetchone()
    assert r[2] == pytest.approx(r[0] - r[1], abs=1.0)
    gmv = wh.execute("select sum(processed_value_usd) from gold.gold_daily_transaction_summary").fetchone()[0]
    assert r[3] == pytest.approx(gmv, abs=1.0)


def test_usd_conversion(wh, small_cfg):
    df = wh.execute("select currency, amount, amount_usd from silver.transactions where amount is not null").df()
    expected = (df.amount * df.currency.map(small_cfg["fx_to_usd"])).round(2)
    assert (abs(expected - df.amount_usd) <= 0.011).all()


def test_refund_totals(wh):
    g = wh.execute("select sum(refunds), sum(refund_value_usd) from gold.gold_refund_analysis").fetchone()
    s = wh.execute("select count(*), sum(r.refund_amount*f.usd_rate) from silver.refunds r "
                   "join silver.fx_rates f using (currency)").fetchone()
    assert g[0] == s[0] and g[1] == pytest.approx(s[1], abs=1.0)


def test_kpi_consistency(wh):
    k = wh.execute("select * from gold.gold_kpi_overview").df().iloc[0]
    assert k.matched_transactions + k.open_exceptions == k.reconciled_universe
    assert k.reconciliation_rate == pytest.approx(k.matched_transactions / k.reconciled_universe, abs=1e-4)
    assert k.successful_transactions + k.failed_transactions <= k.total_transactions


def test_settlement_reconciliation_rollup(wh):
    g = wh.execute("select sum(transactions), sum(amount_at_risk_usd) from gold.gold_settlement_reconciliation").fetchone()
    s = wh.execute("select count(*), sum(amount_at_risk_usd) from recon.reconciliation_results").fetchone()
    assert g[0] == s[0] and g[1] == pytest.approx(s[1], abs=1.0)
