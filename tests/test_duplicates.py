"""Duplicate handling: ingestion replays removed in Silver, business duplicates flagged in recon."""
import pandas as pd

from fintech_platform.pipeline.silver import _dedupe


def test_exact_replays_removed_and_counted(wh, truth):
    stats = wh.execute("select table_name, exact_duplicates_removed from ops.silver_stats").df().set_index("table_name")
    for row in truth["exact_duplicates"].itertuples():
        assert stats.loc[row.table, "exact_duplicates_removed"] == row.replayed_rows


def test_silver_primary_keys_unique(wh):
    for table, key in [("transactions", "transaction_id"), ("gateway_records", "gateway_ref"),
                       ("ledger_records", "ledger_entry_id"), ("bank_settlements", "settlement_id")]:
        dup = wh.execute(f"select count(*) - count(distinct {key}) from silver.{table}").fetchone()[0]
        assert dup == 0, table


def test_business_duplicates_survive_silver_and_are_flagged(wh, truth):
    dup_ids = truth["reconciliation"].query("expected_status == 'DUPLICATE'").transaction_id.tolist()
    counts = wh.execute("select transaction_id, count(*) n from silver.gateway_records group by 1 having n > 1").df()
    assert set(dup_ids) == set(counts.transaction_id)
    flagged = wh.execute("select transaction_id from recon.reconciliation_results where recon_status='DUPLICATE'").df()
    assert set(flagged.transaction_id) == set(dup_ids)


def test_dedupe_unit_keeps_first_occurrence():
    df = pd.DataFrame({"transaction_id": ["A", "A", "B", "B"], "_record_hash": ["h1", "h1", "h2", "h3"],
                       "_row_number": [1, 2, 3, 4], "v": [1, 1, 2, 3]})
    out, stats = _dedupe("transactions", df)
    assert stats == {"rows_in": 4, "exact_duplicates_removed": 1, "key_conflicts_removed": 1}
    assert out.set_index("transaction_id").loc["B", "v"] == 2


def test_duplicate_revenue_not_double_counted(wh):
    gold = wh.execute("select sum(mdr_revenue_usd) from gold.gold_revenue_analysis").fetchone()[0]
    direct = wh.execute("""
        with g as (select transaction_id, mdr_fee from silver.gateway_records where gateway_status='SUCCESS'
                   qualify row_number() over (partition by transaction_id order by processed_at, gateway_ref)=1)
        select sum(g.mdr_fee * f.usd_rate) from silver.transactions t join g using (transaction_id)
        join silver.fx_rates f using (currency) where t.status_resolved='SUCCESS'""").fetchone()[0]
    assert abs(gold - direct) < 0.5
