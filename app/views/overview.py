"""Executive overview."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import data_access as da
import theme as t
from views.common import header


def _trail():
    """Two linked 100% bars: all payments, then the exception slice expanded."""
    s = da.q("""select recon_status, count(*) n from recon.reconciliation_results group by 1 order by n desc""")
    total = int(s.n.sum())
    matched = int(s.loc[s.recon_status == "MATCHED", "n"].sum())
    exc = s[s.recon_status != "MATCHED"].reset_index(drop=True)
    n_exc = int(exc.n.sum())
    m_share = matched / total
    fig = go.Figure()
    fig.add_bar(y=["all"], x=[m_share], orientation="h", marker_color=t.STATUS_COLORS["MATCHED"],
                text=f"Matched  {matched:,}  ({m_share:.1%})", textposition="inside", insidetextanchor="start",
                textfont=dict(color="white", size=13), hovertemplate=f"Matched: {matched:,}<extra></extra>", width=0.42)
    fig.add_bar(y=["all"], x=[1 - m_share], orientation="h", marker_color="#B42318",
                hovertemplate=f"Exceptions: {n_exc:,}<extra></extra>", width=0.42)
    for r in exc.itertuples():
        share = r.n / n_exc
        fig.add_bar(y=["exceptions"], x=[share], orientation="h", marker_color=t.STATUS_COLORS[r.recon_status],
                    marker_line=dict(color="white", width=1.5), width=0.42,
                    text=f"{t.label(r.recon_status)}<br>{int(r.n):,}" if share > 0.12 else f"{int(r.n):,}", textangle=0,
                    textposition="inside", insidetextanchor="middle", textfont=dict(color="white", size=12),
                    hovertemplate=f"{t.label(r.recon_status)}: {int(r.n):,} ({share:.1%} of exceptions)<extra></extra>")
    # the "zoom" wedge linking the exception slice to its breakdown
    fig.add_shape(type="path", xref="x", yref="y", layer="below", line=dict(width=0),
                  fillcolor="rgba(180,35,24,0.08)", path=f"M {m_share},0.79 L 1,0.79 L 1,0.21 L 0,0.21 Z")
    fig.update_layout(barmode="stack", height=300, showlegend=False, margin=dict(l=8, r=8, t=10, b=8),
                      xaxis=dict(range=[0, 1], visible=False),
                      yaxis=dict(categoryorder="array", categoryarray=["exceptions", "all"], tickvals=["exceptions", "all"],
                                 ticktext=[f"{n_exc:,} exceptions<br>by type", f"{total:,} payments<br>with money movement"],
                                 tickfont=dict(size=12, color=t.INK)))
    return fig


def render():
    header("Executive overview", "Where every captured payment stands across the gateway, internal ledger and bank, "
                                 "and how much money needs attention.")
    k = da.kpis()
    target = da.CFG["quality"]["reconciliation_rate_target"]
    rr = float(k["reconciliation_rate"])
    t.kpi_strip([
        ("Total transactions", t.num(k["total_transactions"]), "all attempts in period", t.INK),
        ("Processed value", t.money(k["processed_value_usd"]), "successful, USD-normalised", t.TEAL),
        ("Successful", t.num(k["successful_transactions"]), f"{t.pct(k['success_rate'])} success rate", t.TEAL),
        ("Failed", t.num(k["failed_transactions"]), "declined or errored", "#B42318"),
        ("Reconciliation rate", t.pct(rr, 2), f"target {t.pct(target, 0)}", t.TEAL if rr >= target else "#C2780A"),
        ("Outstanding settlement", t.money(k["outstanding_settlement_usd"]), "captured, not yet received", "#B42318"),
    ])

    c1, c2 = st.columns([1.75, 1], gap="medium")
    with c1:
        t.section("Reconciliation flow", "Each captured payment is traced through all three systems and given one outcome.")
        st.plotly_chart(_trail(), use_container_width=True, config={"displayModeBar": False})
        st.caption("The shaded wedge expands the exception slice of the top bar into its causes.")
    with c2:
        t.section("Value needing attention", "Amount at risk by exception type (USD).")
        e = da.q("""select recon_status, count(*) n, sum(amount_at_risk_usd) v from recon.reconciliation_results
                    where recon_status <> 'MATCHED' group by 1 order by v""")
        fig = go.Figure(go.Bar(x=e.v, y=[t.label(s) for s in e.recon_status], orientation="h",
                               marker_color=[t.STATUS_COLORS[s] for s in e.recon_status],
                               text=[t.money(v) for v in e.v], textposition="outside", cliponaxis=False,
                               customdata=e.n, hovertemplate="%{y}: %{x:,.0f} USD<br>%{customdata:,} txns<extra></extra>"))
        fig.update_layout(height=300, margin=dict(l=8, r=70, t=10, b=8), xaxis=dict(visible=False))
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    d = da.q("select * from gold.gold_daily_transaction_summary order by txn_date")
    t.section("Daily processing", "Processed value (bars) and authorisation success rate (line).")
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=d.txn_date, y=d.processed_value_usd, name="Processed value (USD)", marker_color="#9FB3C8")
    fig.add_scatter(x=d.txn_date, y=d.success_rate, name="Success rate", line=dict(color=t.TEAL, width=2),
                    secondary_y=True)
    fig.update_yaxes(tickformat=".0%", secondary_y=True, range=[0.8, 1.0], showgrid=False)
    fig.update_yaxes(tickprefix="$", secondary_y=False)
    fig.update_layout(height=320, bargap=0.15)
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    t.section("Top findings", "Generated by the rule-based insight engine from today's data.")
    ins = da.q("select * from gold.business_insights order by insight_id limit 4")
    cols = st.columns(2, gap="medium")
    for i, r in enumerate(ins.itertuples()):
        with cols[i % 2]:
            st.markdown(f"<div class='insight'><div class='row1'>{t.status_pill(r.severity)}"
                        f"<span class='cat'>{t.esc(r.category)}</span></div><h3>{t.esc(r.title)}</h3>"
                        f"<div style='font-size:0.88rem'>{t.esc(r.finding)}</div></div>", unsafe_allow_html=True)
    st.caption("Business impact and recommended actions for every finding are on the Business insights page.")
