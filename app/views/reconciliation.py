"""Reconciliation center: outcomes, pairwise comparisons and exception investigation."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import data_access as da
import theme as t
from views.common import header

PAIR_LABELS = {"gateway_vs_ledger": "Gateway ↔ Ledger", "ledger_vs_bank": "Ledger ↔ Bank",
               "gateway_vs_bank": "Gateway ↔ Bank"}
OUTCOMES = ["MATCH", "AMOUNT_DIFF", "CURRENCY_MISMATCH", "LEFT_MISSING", "RIGHT_MISSING", "BOTH_MISSING"]


def _fmt(v, cur=""):
    return "—" if v is None or pd.isna(v) else f"{cur} {float(v):,.2f}".strip()


def investigation(txn_id: str) -> None:
    r = da.q("select * from recon.reconciliation_results where transaction_id = ?", (txn_id,))
    if r.empty:
        st.info("Select an exception in the queue to investigate it.")
        return
    r = r.iloc[0]
    cur = r.currency
    color = t.STATUS_COLORS.get(r.recon_status, t.MUTED)
    t.callout(f"{t.status_pill(r.recon_status)}&nbsp;&nbsp;{t.status_pill(r.severity)}&nbsp;&nbsp;"
              f"<span class='mono'>{t.esc(txn_id)}</span><br><br>{t.esc(r.explanation)}<br><br>"
              f"<b>Owner:</b> {t.esc(r.owner_team)} &nbsp;·&nbsp; <b>Next step:</b> {t.esc(r.recommended_action)}", color)

    def diff_cell(pair):
        out = r[pair]
        d = r[f"{pair}_diff"]
        c = t.TEAL if out == "MATCH" else "#B42318"
        return f"<span style='color:{c};font-weight:600'>{t.label(out)}</span>" + (
            f" ({_fmt(d)})" if out in ("AMOUNT_DIFF", "CURRENCY_MISMATCH") else "")

    c1, c2, c3 = st.columns(3, gap="small")
    gw_ok, led_ok, bk_ok = r.gateway_count > 0, r.ledger_count > 0, r.bank_count > 0
    with c1:
        st.markdown(t.kv_panel("Payment gateway", [
            ("Records", int(r.gateway_count)), ("Reference", r.gateway_ref or "—"),
            ("Amount", _fmt(r.gateway_amount, cur)), ("MDR fee", _fmt(r.mdr_fee, cur)),
            ("Processed at", str(r.gateway_processed_at)[:19] if gw_ok else "—")],
            t.TEAL if gw_ok and r.gateway_count == 1 else "#B42318"), unsafe_allow_html=True)
    with c2:
        st.markdown(t.kv_panel("Internal ledger", [
            ("Records", int(r.ledger_count)), ("Entry", r.ledger_entry_id or "—"),
            ("Amount", _fmt(r.ledger_amount, cur)), ("Posted at", str(r.ledger_posted_at)[:19] if led_ok else "—"),
            ("vs gateway", diff_cell("gateway_vs_ledger"), True)],
            t.TEAL if led_ok and r.gateway_vs_ledger == "MATCH" else "#B42318"), unsafe_allow_html=True)
    with c3:
        st.markdown(t.kv_panel("Bank settlement", [
            ("Records", int(r.bank_count)), ("Settlement", r.settlement_id or "—"),
            ("Gross amount", _fmt(r.bank_amount, cur)), ("Bank / batch", f"{r.bank_name or '—'} / {r.batch_id or '—'}"),
            ("Settled", f"{str(r.settlement_date)[:10]} (T+{int(r.settlement_delay_days)})" if bk_ok else "—"),
            ("vs ledger", diff_cell("ledger_vs_bank"), True)],
            t.TEAL if bk_ok and r.ledger_vs_bank == "MATCH" and r.recon_status != "DELAYED_SETTLEMENT" else "#B42318"),
            unsafe_allow_html=True)
    if r.gateway_count > 1:
        st.markdown("**All gateway captures for this transaction**")
        st.dataframe(da.q("select gateway_ref, amount, currency, gateway_status, processed_at from silver.gateway_records "
                          "where transaction_id = ? order by processed_at", (txn_id,)), hide_index=True,
                     use_container_width=True)


def render():
    header("Reconciliation center", "Three-way matching of gateway captures, ledger postings and bank settlements, "
                                    "with an investigation queue for every exception.")
    s = da.q("select recon_status, count(*) n, sum(reference_amount_usd) v, sum(amount_at_risk_usd) risk, "
             "sum(max_amount_diff*usd_rate) diff from recon.reconciliation_results group by 1")
    total = s.n.sum()
    matched = s.loc[s.recon_status == "MATCHED", "n"].sum()
    t.kpi_strip([
        ("Reconciled universe", t.num(total), "transactions with ≥1 money movement", t.INK),
        ("Matched", t.num(matched), t.pct(matched / total, 2), t.TEAL),
        ("Exceptions", t.num(total - matched), t.pct(1 - matched / total, 2), "#B42318"),
        ("Value at risk", t.money(s.risk.sum()), "sum over open exceptions", "#C2780A"),
        ("Amount differences", t.money(s["diff"].sum()), "absolute, beyond tolerance", "#2563EB"),
    ])

    c1, c2 = st.columns([1, 1], gap="medium")
    with c1:
        t.section("Matched vs unmatched", "Count of transactions per reconciliation outcome.")
        s2 = s.sort_values("n")
        fig = go.Figure(go.Bar(x=s2.n, y=[t.label(x) for x in s2.recon_status], orientation="h",
                               marker_color=[t.STATUS_COLORS[x] for x in s2.recon_status],
                               text=[f"{int(n):,}" for n in s2.n], textposition="outside", cliponaxis=False))
        fig.update_layout(height=330, xaxis=dict(type="log", title="transactions (log scale)"), margin=dict(r=50))
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    with c2:
        t.section("Pairwise comparison results", "Every pair of systems is compared independently.")
        rows = []
        for pair, lbl in PAIR_LABELS.items():
            p = da.q(f"select {pair} outcome, count(*) n from recon.reconciliation_results group by 1")
            for o in OUTCOMES:
                rows.append({"pair": lbl, "outcome": t.label(o), "n": int(p.loc[p.outcome == o, "n"].sum())})
        m = pd.DataFrame(rows).pivot(index="pair", columns="outcome", values="n")[[t.label(o) for o in OUTCOMES]]
        fig = px.imshow(m.where(m > 0), text_auto=",", aspect="auto",
                        color_continuous_scale=[[0, "#E6F2F1"], [0.3, "#7FC2BB"], [1, t.TEAL]])
        fig.update_traces(xgap=3, ygap=3)
        fig.update_layout(height=330, coloraxis_showscale=False, xaxis_title=None, yaxis_title=None)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    c3, c4 = st.columns([1.3, 1], gap="medium")
    with c3:
        t.section("Exceptions over time", "Daily count by type (transaction date).")
        d = da.q("select txn_date, recon_status, transactions from gold.gold_settlement_reconciliation "
                 "where recon_status <> 'MATCHED' order by 1")
        fig = px.bar(d, x="txn_date", y="transactions", color="recon_status", color_discrete_map=t.STATUS_COLORS,
                     labels={"txn_date": "", "transactions": "exceptions", "recon_status": ""})
        fig.for_each_trace(lambda tr: tr.update(name=t.label(tr.name)))
        fig.update_layout(height=320, bargap=0.1)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    with c4:
        t.section("Amount differences", "Absolute difference for amount mismatches, by the system that disagrees.")
        a = da.q("select max_amount_diff*usd_rate diff_usd, mismatch_source from recon.reconciliation_results "
                 "where recon_status='AMOUNT_MISMATCH'")
        fig = px.histogram(a, x="diff_usd", color="mismatch_source", nbins=40, log_x=False,
                           color_discrete_sequence=[t.INK, "#2563EB", "#C2780A", t.MUTED],
                           labels={"diff_usd": "difference (USD)", "mismatch_source": ""})
        fig.update_layout(height=320, bargap=0.05, yaxis_title="transactions")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    t.section("Exception queue", "Prioritised by severity and value at risk. Select a row to investigate.")
    f1, f2, f3, f4 = st.columns([1.3, 1, 1, 1.2])
    types = da.q("select distinct exception_type from gold.gold_exception_management order by 1").exception_type.tolist()
    sel_types = f1.multiselect("Exception type", types, default=types, format_func=t.label)
    sel_sev = f2.multiselect("Severity", ["HIGH", "MEDIUM", "LOW"], default=["HIGH", "MEDIUM", "LOW"], format_func=t.label)
    owners = da.q("select distinct owner_team from gold.gold_exception_management order by 1").owner_team.tolist()
    sel_owner = f3.multiselect("Owner team", owners, default=owners)
    search = f4.text_input("Transaction / customer ID", placeholder="TXN000… or C00…")
    ex = da.q("select * from gold.gold_exception_management")
    ex = ex[ex.exception_type.isin(sel_types) & ex.severity.isin(sel_sev) & ex.owner_team.isin(sel_owner)]
    if search:
        ex = ex[ex.transaction_id.str.contains(search.strip(), case=False) | ex.customer_id.fillna("").str.contains(search.strip(), case=False)]
    view = ex[["transaction_id", "exception_type", "severity", "owner_team", "txn_date", "age_days", "currency",
               "gateway_amount", "ledger_amount", "bank_amount", "amount_at_risk_usd", "bank_name", "dispute_status"]]
    ev = st.dataframe(view, hide_index=True, use_container_width=True, height=330, on_select="rerun",
                      selection_mode="single-row", key="exq",
                      column_config={"amount_at_risk_usd": st.column_config.NumberColumn("At risk (USD)", format="$%.2f"),
                                     "txn_date": st.column_config.DateColumn("Txn date"),
                                     "exception_type": "Exception", "age_days": "Age (days)"})
    st.download_button("Download exception queue (CSV)", ex.to_csv(index=False).encode(), "exception_queue.csv",
                       "text/csv", icon=":material/download:")
    rows = ev.selection.rows if ev and ev.selection else []
    t.section("Investigation", "Side-by-side view of what each system recorded.")
    if rows:
        investigation(view.iloc[rows[0]].transaction_id)
    elif not view.empty:
        investigation(view.iloc[0].transaction_id)

    with st.expander("Active matching rules (config/settings.yaml)"):
        st.dataframe(da.q("select * from recon.matching_rules").T.rename(columns={0: "value"}), use_container_width=True)
