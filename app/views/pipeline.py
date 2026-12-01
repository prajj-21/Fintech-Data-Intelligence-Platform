"""Pipeline runs and data lineage."""
from __future__ import annotations

import plotly.express as px
import streamlit as st

import data_access as da
import theme as t
from views.common import header

LINEAGE = """
digraph G {
  rankdir=LR; bgcolor="transparent"; nodesep=0.25; ranksep=0.55;
  node [shape=box style="rounded,filled" fontname="IBM Plex Sans" fontsize=11 color="#D9DFE7" fillcolor="#FFFFFF" fontcolor="#14213D"];
  edge [color="#9FB3C8" arrowsize=0.6];
  subgraph cluster_raw { label="Source systems (raw files)"; fontname="IBM Plex Sans"; fontsize=11; color="#D9DFE7";
    core [label="Customer transaction DB\\ncustomers · merchants · transactions\\nrefunds (CSV)"];
    gw [label="Payment gateway\\n(JSON lines)"]; led [label="Internal ledger\\n(CSV)"];
    bank [label="Bank settlement\\n(CSV)"]; disp [label="Dispute management\\n(JSON)"]; }
  bronze [label="Bronze\\nraw text + ingestion metadata\\n(source, batch, hash, timestamp)" fillcolor="#F3E7DA"];
  silver [label="Silver (PySpark / pandas)\\nclean · standardise · dedupe\\nvalidate · impute with flags" fillcolor="#E8EDF3"];
  recon [label="Reconciliation engine\\n3-way deterministic matching" fillcolor="#E6F2F1"];
  anom [label="Anomaly detection\\nz-score · IQR · rules" fillcolor="#E6F2F1"];
  dq [label="Data quality rules\\nnull · duplicate · schema · RI" fillcolor="#E6F2F1"];
  gold [label="Gold (dbt-duckdb)\\n9 analytical models + tests" fillcolor="#FDF3D8"];
  ins [label="Insight engine"]; app [label="Streamlit dashboard" fillcolor="#14213D" fontcolor="#FFFFFF"];
  {core gw led bank disp} -> bronze -> silver; silver -> {recon anom dq}; recon -> anom;
  {silver recon anom dq} -> gold -> ins -> app; gold -> app;
}
"""


def render():
    header("Pipeline and lineage", "How data moves from source files to this dashboard, and what the last run did.")
    run = da.last_run()
    steps = da.q("select * from ops.pipeline_steps")
    counts = da.q("""select schema_name as layer, table_name, estimated_size as rows from duckdb_tables()
                     where schema_name in ('bronze','silver','recon','analytics','dq','gold') order by 1, 2""")
    t.kpi_strip([
        ("Last run", run.get("run_id", "—"), str(run.get("started_at", ""))[:19], t.INK),
        ("Silver engine", str(run.get("engine", "—")).capitalize(), "pandas or PySpark", t.TEAL),
        ("Gold runner", str(run.get("gold_runner", "—")), "dbt or built-in SQL runner", t.TEAL),
        ("Total runtime", f"{run.get('total_seconds', 0):.1f}s", f"{len(steps)} steps", "#2563EB"),
        ("Tables", t.num(len(counts)), "across 6 schemas", "#6941C6"),
    ])
    t.section("Lineage")
    st.graphviz_chart(LINEAGE, use_container_width=True)
    c1, c2 = st.columns([1, 1], gap="medium")
    with c1:
        t.section("Step durations (last run)")
        fig = px.bar(steps.iloc[::-1], x="duration_seconds", y="step", color="layer", orientation="h",
                     labels={"duration_seconds": "seconds", "step": "", "layer": ""})
        fig.update_layout(height=360)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    with c2:
        t.section("Warehouse tables")
        st.dataframe(counts, hide_index=True, use_container_width=True, height=360)
    with st.expander("Run summary (JSON)"):
        st.json(run.get("summary", {}))
