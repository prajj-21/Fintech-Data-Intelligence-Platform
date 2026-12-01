"""Transaction explorer: search, filter, inspect and export."""
from __future__ import annotations

import datetime as dt

import streamlit as st

import data_access as da
import theme as t
from views.common import header

BASE = """
select t.transaction_id, t.created_at, t.customer_id, c.full_name as customer, t.merchant_id, m.merchant_name,
       t.merchant_category, t.payment_method, t.channel, t.currency, t.amount, t.amount_usd,
       t.status_resolved as status, t.status_raw, t.status_valid, coalesce(r.recon_status, 'NOT_APPLICABLE') as recon_status,
       t.amount_imputed, t.merchant_category_imputed
from silver.transactions t
left join silver.customers c using (customer_id)
left join silver.merchants m using (merchant_id)
left join recon.reconciliation_results r using (transaction_id)
"""


def details(txn_id: str) -> None:
    tx = da.q(BASE + " where t.transaction_id = ?", (txn_id,)).iloc[0]
    tabs = st.tabs(["Overview", "Source records", "Refunds and disputes", "Risk flags"])
    with tabs[0]:
        c1, c2 = st.columns(2)
        c1.markdown(t.kv_panel("Transaction", [
            ("ID", f"<span class='mono'>{t.esc(tx.transaction_id)}</span>", True), ("Created", str(tx.created_at)[:19]),
            ("Amount", f"{tx.currency} {tx.amount:,.2f} (USD {tx.amount_usd:,.2f})"),
            ("Status", t.status_pill(tx.status), True), ("Raw status", repr(tx.status_raw)),
            ("Reconciliation", t.status_pill(tx.recon_status), True),
            ("Method / channel", f"{tx.payment_method} / {tx.channel or 'unknown'}")]), unsafe_allow_html=True)
        cust = da.q("select * from gold.gold_customer_transaction_summary where customer_id = ?", (tx.customer_id,))
        if not cust.empty:
            cu = cust.iloc[0]
            c2.markdown(t.kv_panel("Customer", [
                ("Customer", f"{cu.full_name} ({cu.customer_id})"), ("Segment / risk", f"{cu.segment} / {cu.risk_tier}"),
                ("Country / KYC", f"{cu.country} / {cu.kyc_status}"), ("Transactions", f"{int(cu.total_transactions):,}"),
                ("Lifetime value", t.money(cu.lifetime_value_usd, digits=2)),
                ("Refunds / disputes", f"{int(cu.refunds)} / {int(cu.disputes)}"),
                ("Anomaly flags", int(cu.anomaly_flags))]), unsafe_allow_html=True)
        notes = []
        if tx.amount_imputed:
            notes.append("Amount was missing in the core DB and was imputed from the gateway record.")
        if tx.merchant_category_imputed:
            notes.append("Merchant category was missing and was filled from the merchant master.")
        if not tx.status_valid:
            notes.append(f"Raw status {tx.status_raw!r} is not a recognised value; status was resolved from the gateway.")
        for n in notes:
            t.callout(t.esc(n), "#C2780A")
    with tabs[1]:
        for title, sql in (("Payment gateway", "select * exclude (_record_hash) from silver.gateway_records where transaction_id=?"),
                           ("Internal ledger", "select * exclude (_record_hash) from silver.ledger_records where transaction_id=?"),
                           ("Bank settlement", "select * exclude (_record_hash) from silver.bank_settlements where transaction_id=?")):
            st.markdown(f"**{title}**")
            df = da.q(sql, (txn_id,))
            st.dataframe(df, hide_index=True, use_container_width=True) if not df.empty else st.caption("No record in this system.")
    with tabs[2]:
        st.markdown("**Refunds**")
        st.dataframe(da.q("select * exclude (_record_hash) from silver.refunds where transaction_id=?", (txn_id,)), hide_index=True, use_container_width=True)
        st.markdown("**Disputes**")
        st.dataframe(da.q("select * exclude (_record_hash) from silver.disputes where transaction_id=?", (txn_id,)), hide_index=True, use_container_width=True)
    with tabs[3]:
        an = da.q("select anomaly_type, risk_score, severity, explanation from analytics.anomalies where transaction_id=? "
                  "or (transaction_id is null and customer_id=?)", (txn_id, tx.customer_id))
        st.dataframe(an, hide_index=True, use_container_width=True) if not an.empty else st.caption("No anomaly flags for this transaction or customer.")


def render():
    header("Transaction explorer", "Search and filter all 50,000 transactions, inspect source records and export what you find.")
    bounds = da.q("select min(created_date)::date lo, max(created_date)::date hi from silver.transactions").iloc[0]
    with st.container(border=True):
        c = st.columns([1.4, 1, 1, 1, 1])
        dr = c[0].date_input("Date range", (bounds.lo, bounds.hi), min_value=bounds.lo, max_value=bounds.hi)
        status = c[1].multiselect("Status", ["SUCCESS", "FAILED", "UNKNOWN"], format_func=t.label)
        method = c[2].multiselect("Payment method", ["CARD", "UPI", "WALLET", "BANK_TRANSFER"], format_func=t.label)
        cur = c[3].multiselect("Currency", list(da.CFG["fx_to_usd"]))
        recon = c[4].multiselect("Reconciliation", ["MATCHED", "AMOUNT_MISMATCH", "MISSING_IN_GATEWAY", "MISSING_IN_LEDGER",
                                                    "MISSING_IN_BANK", "DUPLICATE", "DELAYED_SETTLEMENT", "NOT_APPLICABLE"],
                                 format_func=t.label)
        c2 = st.columns([2, 1, 1, 1])
        search = c2[0].text_input("Search", placeholder="Transaction ID, customer ID, customer or merchant name")
        min_usd = c2[1].number_input("Min amount (USD)", min_value=0.0, value=0.0, step=50.0)
        max_usd = c2[2].number_input("Max amount (USD)", min_value=0.0, value=0.0, step=50.0, help="0 = no limit")
        only_issues = c2[3].toggle("Only records with data issues", help="Invalid status, imputed amount or category")

    where, params = ["1=1"], []
    if isinstance(dr, (tuple, list)) and len(dr) == 2:
        where.append("t.created_date between ? and ?")
        params += [dt.datetime.combine(dr[0], dt.time()), dt.datetime.combine(dr[1], dt.time())]
    for col, vals in (("t.status_resolved", status), ("t.payment_method", method), ("t.currency", cur),
                      ("coalesce(r.recon_status, 'NOT_APPLICABLE')", recon)):
        if vals:
            where.append(f"{col} in ({','.join('?' * len(vals))})")
            params += vals
    if search:
        where.append("(t.transaction_id ilike ? or t.customer_id ilike ? or c.full_name ilike ? or m.merchant_name ilike ?)")
        params += [f"%{search.strip()}%"] * 4
    if min_usd:
        where.append("t.amount_usd >= ?"); params.append(min_usd)
    if max_usd:
        where.append("t.amount_usd <= ?"); params.append(max_usd)
    if only_issues:
        where.append("(not t.status_valid or t.amount_imputed or t.merchant_category_imputed)")
    sql = BASE + " where " + " and ".join(where) + " order by t.created_at desc"
    df = da.q(sql, tuple(params))

    t.kpi_strip([
        ("Matching transactions", t.num(len(df)), "after filters", t.INK),
        ("Value (USD)", t.money(df.amount_usd.sum()), "all statuses", t.TEAL),
        ("Success rate", t.pct((df.status == "SUCCESS").mean()) if len(df) else "—", "of filtered set", t.TEAL),
        ("Unique customers", t.num(df.customer_id.nunique()), "", "#2563EB"),
    ])
    shown = df.head(5000)
    if len(df) > 5000:
        st.caption(f"Showing the 5,000 most recent of {len(df):,} matches. The export contains all of them.")
    ev = st.dataframe(shown.drop(columns=["status_raw", "status_valid", "amount_imputed", "merchant_category_imputed"]),
                      hide_index=True, use_container_width=True, height=420, on_select="rerun",
                      selection_mode="single-row", key="txgrid",
                      column_config={"amount": st.column_config.NumberColumn(format="%.2f"),
                                     "amount_usd": st.column_config.NumberColumn("USD", format="$%.2f"),
                                     "created_at": st.column_config.DatetimeColumn("Created", format="YYYY-MM-DD HH:mm")})
    st.download_button(f"Export {len(df):,} rows (CSV)", df.to_csv(index=False).encode(), "transactions_filtered.csv",
                       "text/csv", icon=":material/download:")
    rows = ev.selection.rows if ev and ev.selection else []
    t.section("Transaction details", "Select a row above to load its full lineage.")
    if rows:
        details(shown.iloc[rows[0]].transaction_id)
    else:
        st.caption("No transaction selected.")
