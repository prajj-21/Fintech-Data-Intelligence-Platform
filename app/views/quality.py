"""Data quality center: null, duplicate, schema and business-rule checks."""
from __future__ import annotations

import plotly.express as px
import streamlit as st

import data_access as da
import theme as t
from views.common import header


def _style(df):
    def color(v):
        c = t.DQ_COLORS.get(v)
        return f"color:{c};font-weight:600" if c else ""
    return df.style.map(color, subset=["status"])


def _table(df):
    cols = ["rule_id", "layer", "table_name", "column_name", "check_type", "description", "severity",
            "total_records", "failed_records", "failure_rate", "threshold", "status"]
    st.dataframe(_style(df[cols]), hide_index=True, use_container_width=True,
                 column_config={"failure_rate": st.column_config.NumberColumn(format="%.4f"),
                                "threshold": st.column_config.NumberColumn(format="%.3f")})


def render():
    header("Data quality center", "Checks run on every pipeline execution against raw (Bronze) and cleaned (Silver) data. "
                                  "Failing records are kept and flagged, never silently dropped.")
    r = da.q("select * from dq.rule_results order by rule_id")
    stats = da.q("select * from ops.silver_stats")
    import numpy as np
    w = np.where(r.severity == "ERROR", 2.0, 1.0)
    score = float(np.average(r.pass_rate, weights=w))
    counts = r.status.value_counts()
    t.kpi_strip([
        ("Quality score", f"{score * 100:.2f}", "weighted pass rate (errors ×2)", t.TEAL),
        ("Rules evaluated", t.num(len(r)), f"{r.table_name.nunique()} tables, 2 layers", t.INK),
        ("Passed", t.num(counts.get("PASS", 0)), "", t.TEAL),
        ("Warnings", t.num(counts.get("WARN", 0)), "WARN rules above threshold", "#C2780A"),
        ("Failed", t.num(counts.get("FAIL", 0)), "ERROR rules above threshold", "#B42318"),
        ("Duplicates removed", t.num(stats.exact_duplicates_removed.sum()), "exact replays, Bronze → Silver", "#6941C6"),
    ])
    c1, c2 = st.columns([1.2, 1], gap="medium")
    with c1:
        t.section("Rule outcomes by check type")
        g = r.groupby(["check_type", "status"]).size().reset_index(name="rules")
        fig = px.bar(g, x="rules", y="check_type", color="status", orientation="h", color_discrete_map=t.DQ_COLORS,
                     labels={"check_type": "", "status": ""})
        fig.update_layout(height=330)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    with c2:
        t.section("Breaching rules", "Failure rate against the rule's tolerated threshold.")
        b = r[r.status != "PASS"].assign(rule=lambda d: d.table_name + "." + d.column_name + " · " + d.check_type.str.lower())
        fig = px.bar(b.sort_values("failure_rate"), x="failure_rate", y="rule", color="status", orientation="h",
                     color_discrete_map=t.DQ_COLORS, labels={"failure_rate": "", "rule": "", "status": ""})
        fig.update_xaxes(tickformat=".1%")
        fig.update_layout(height=330, showlegend=False)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    tabs = st.tabs(["Failed and warning rules", "Null checks", "Duplicate checks", "Schema validation", "All rules", "Silver load statistics"])
    with tabs[0]:
        bad = r[r.status != "PASS"]
        _table(bad)
        if not bad.empty:
            rid = st.selectbox("Show failing records for rule", bad.rule_id,
                               format_func=lambda x: f"{x} · {bad.set_index('rule_id').loc[x, 'description']}")
            smp = da.q("select record_key from dq.failed_samples where rule_id = ?", (rid,))
            st.caption(f"First {len(smp)} failing record keys (up to 200 are stored per rule).")
            st.dataframe(smp, hide_index=True, use_container_width=True, height=220)
    with tabs[1]:
        _table(r[r.check_type == "NOT_NULL"])
    with tabs[2]:
        _table(r[r.check_type.isin(["UNIQUE", "DUPLICATE_ROWS"])])
    with tabs[3]:
        _table(r[r.check_type.isin(["SCHEMA", "TYPE_CAST"])])
    with tabs[4]:
        _table(r)
    with tabs[5]:
        st.dataframe(stats, hide_index=True, use_container_width=True)
