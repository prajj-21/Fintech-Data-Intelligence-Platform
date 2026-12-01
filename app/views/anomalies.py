"""Anomaly monitoring: explainable statistical and rule-based flags."""
from __future__ import annotations

import plotly.express as px
import streamlit as st

import data_access as da
import theme as t
from views.common import header

TYPE_COLORS = {"UNUSUALLY_HIGH_TRANSACTION": "#B42318", "REPEATED_TRANSACTION": "#6941C6",
               "MULTIPLE_FAILED_PAYMENTS": "#C2780A", "ABNORMAL_REFUND_PATTERN": "#2563EB",
               "UNEXPECTED_SETTLEMENT_DELAY": "#5B6B82"}


def render():
    header("Anomaly monitoring", "Explainable signals from robust statistics and business rules. Every flag needs an "
                                 "analyst's review; none is a confirmed fraud finding.")
    a = da.q("select * from analytics.anomalies")
    t.kpi_strip([
        ("Flags raised", t.num(len(a)), "requires review", t.INK),
        ("High severity", t.num((a.severity == "HIGH").sum()), "risk score ≥ 80", "#B42318"),
        ("Customers involved", t.num(a.customer_id.nunique()), "", "#2563EB"),
        ("Detection methods", t.num(a.anomaly_type.nunique()), "modified z-score, IQR, z-score, rules", t.TEAL),
    ])
    c1, c2 = st.columns([1, 1.2], gap="medium")
    with c1:
        t.section("Flags by pattern")
        g = a.groupby("anomaly_type").size().reset_index(name="n").sort_values("n")
        fig = px.bar(g, x="n", y=g.anomaly_type.map(t.label), orientation="h", text="n",
                     color="anomaly_type", color_discrete_map=TYPE_COLORS)
        fig.update_layout(height=300, showlegend=False, xaxis_title="flags", yaxis_title=None)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    with c2:
        t.section("Risk score distribution", "Score of 50 = exactly at the method's threshold; 100 = twice the threshold or more.")
        fig = px.histogram(a, x="risk_score", color="anomaly_type", nbins=25, color_discrete_map=TYPE_COLORS,
                           labels={"risk_score": "risk score", "anomaly_type": ""})
        fig.for_each_trace(lambda tr: tr.update(name=t.label(tr.name)))
        fig.update_layout(height=300, bargap=0.05, yaxis_title="flags")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    t.section("Timeline", "When each signal occurred and how strong it was.")
    fig = px.scatter(a, x="event_time", y="risk_score", color="anomaly_type", color_discrete_map=TYPE_COLORS,
                     hover_data=["anomaly_id", "customer_id", "transaction_id"], opacity=0.75,
                     labels={"event_time": "", "risk_score": "risk score", "anomaly_type": ""})
    fig.for_each_trace(lambda tr: tr.update(name=t.label(tr.name)))
    fig.update_traces(marker=dict(size=7, line=dict(width=0)))
    fig.update_layout(height=300)
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    t.section("Review queue", "Select a flag to see the evidence behind it.")
    f1, f2 = st.columns(2)
    types = sorted(a.anomaly_type.unique())
    st_types = f1.multiselect("Pattern", types, default=types, format_func=t.label)
    sev = f2.multiselect("Severity", ["HIGH", "MEDIUM", "LOW"], default=["HIGH", "MEDIUM", "LOW"], format_func=t.label)
    v = a[a.anomaly_type.isin(st_types) & a.severity.isin(sev)].sort_values("risk_score", ascending=False)
    ev = st.dataframe(v[["anomaly_id", "anomaly_type", "severity", "risk_score", "customer_id", "transaction_id",
                         "event_time", "observed_value", "threshold", "method"]],
                      hide_index=True, use_container_width=True, height=320, on_select="rerun",
                      selection_mode="single-row", key="anq",
                      column_config={"risk_score": st.column_config.ProgressColumn("Risk score", min_value=0, max_value=100, format="%.0f")})
    st.download_button("Download flags (CSV)", v.to_csv(index=False).encode(), "anomaly_flags.csv", "text/csv",
                       icon=":material/download:")
    rows = ev.selection.rows if ev and ev.selection else []
    if not len(v):
        return
    r = v.iloc[rows[0]] if rows else v.iloc[0]
    t.callout(f"{t.status_pill(r.anomaly_type)}&nbsp;&nbsp;{t.status_pill(r.severity)}&nbsp;&nbsp;"
              f"<span class='mono'>{t.esc(r.anomaly_id)}</span><br><br>{t.esc(r.explanation)}<br>"
              f"<span style='color:{t.MUTED};font-size:0.82rem'>Method: {t.esc(r.method)}</span>",
              TYPE_COLORS.get(r.anomaly_type, t.MUTED))
    hist = da.q("""select created_at, amount_usd, status_resolved as status, transaction_id from silver.transactions
                   where customer_id = ? order by created_at""", (r.customer_id,))
    if not hist.empty:
        hist["flagged"] = hist.transaction_id.isin(a.loc[a.customer_id == r.customer_id, "transaction_id"])
        fig = px.scatter(hist, x="created_at", y="amount_usd", color="status", symbol="flagged",
                         color_discrete_map={"SUCCESS": t.TEAL, "FAILED": "#B42318", "UNKNOWN": t.MUTED},
                         symbol_map={True: "x", False: "circle"},
                         labels={"created_at": "", "amount_usd": "amount (USD)"},
                         title=f"Transaction history for {r.customer_id} (× = flagged)")
        fig.update_traces(marker=dict(size=9))
        fig.update_layout(height=300)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
