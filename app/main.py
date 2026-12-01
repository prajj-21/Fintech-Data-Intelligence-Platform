"""FinTech Data Intelligence Platform - Streamlit entry point.

Run locally:      streamlit run app/main.py
Databricks Apps:  see app.yaml (same command)
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="FinTech Data Intelligence Platform", page_icon="🏦", layout="wide",
                   initial_sidebar_state="expanded")

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
sys.path.insert(0, str(APP_DIR.parent / "src"))

import data_access as da  # noqa: E402
import theme  # noqa: E402
from views import (anomalies, explorer, financial, insights, overview, pipeline, quality,  # noqa: E402
                   reconciliation)

theme.inject_css()
theme.register_plotly_template()
da.bootstrap()

st.logo(str(APP_DIR / "assets" / "logo.svg"), size="large")

nav = st.navigation({
    "Monitor": [
        st.Page(overview.render, title="Executive overview", icon=":material/space_dashboard:", default=True),
        st.Page(financial.render, title="Financial analytics", icon=":material/payments:", url_path="financial"),
        st.Page(insights.render, title="Business insights", icon=":material/lightbulb:", url_path="insights"),
    ],
    "Operate": [
        st.Page(reconciliation.render, title="Reconciliation center", icon=":material/account_balance:", url_path="reconciliation"),
        st.Page(anomalies.render, title="Anomaly monitoring", icon=":material/troubleshoot:", url_path="anomalies"),
        st.Page(explorer.render, title="Transaction explorer", icon=":material/manage_search:", url_path="explorer"),
    ],
    "Govern": [
        st.Page(quality.render, title="Data quality center", icon=":material/verified:", url_path="quality"),
        st.Page(pipeline.render, title="Pipeline & lineage", icon=":material/account_tree:", url_path="pipeline"),
    ],
})

with st.sidebar:
    run = da.last_run()
    if run:
        st.caption(f"Last pipeline run  \n{run['run_id']}  \nSilver engine: {run['engine']} · Gold: {run['gold_runner']}  \n"
                   f"Seed {run['seed']} · data as of {run['as_of_date']}")
    if st.button("Re-run pipeline", use_container_width=True, help="Rebuild Bronze → Silver → Gold from the raw files"):
        with st.spinner("Running pipeline…"):
            da.rerun_pipeline()
        st.rerun()

nav.run()
