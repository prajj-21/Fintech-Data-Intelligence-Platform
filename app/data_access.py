"""Data access for the dashboard: cached read-only DuckDB queries + auto-bootstrap."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

import duckdb  # noqa: E402

from fintech_platform.config import load_config, resolve_paths  # noqa: E402

CFG = load_config()
PATHS = resolve_paths(CFG)


def warehouse_ready() -> bool:
    if not PATHS.duckdb.exists():
        return False
    try:
        con = duckdb.connect(str(PATHS.duckdb), read_only=True)
        ok = con.execute("select count(*) from information_schema.tables where table_schema='gold' "
                         "and table_name='business_insights'").fetchone()[0] == 1
        con.close()
        return ok
    except Exception:  # noqa: BLE001
        return False


def bootstrap() -> None:
    """First launch (e.g. fresh Databricks App container): build everything once."""
    if warehouse_ready():
        return
    from fintech_platform.pipeline.orchestrator import run_pipeline
    with st.status("Preparing the platform for first use: generating 50,000 transactions and running the "
                   "Bronze → Silver → Gold pipeline (about 15 seconds)…", expanded=False) as status:
        run_pipeline(CFG, engine="pandas", gold_runner="auto")
        status.update(label="Platform ready", state="complete")


def _db_version() -> int:
    """Changes whenever the pipeline publishes a new warehouse (atomic file swap)."""
    try:
        return PATHS.duckdb.stat().st_mtime_ns
    except FileNotFoundError:
        return 0


@st.cache_resource(show_spinner=False, max_entries=1)
def _connection(version: int):
    return duckdb.connect(str(PATHS.duckdb), read_only=True)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=512)
def _q(sql: str, params: tuple, version: int) -> pd.DataFrame:
    cur = _connection(version).cursor()
    try:
        return cur.execute(sql, list(params)).df()
    finally:
        cur.close()


def q(sql: str, params: tuple = ()) -> pd.DataFrame:
    return _q(sql, tuple(params), _db_version())


def reset_connection() -> None:
    try:
        _connection(_db_version()).close()
    except Exception:  # noqa: BLE001
        pass
    st.cache_resource.clear()
    st.cache_data.clear()


def rerun_pipeline(engine: str = "pandas") -> dict:
    from fintech_platform.pipeline.orchestrator import run_pipeline
    reset_connection()
    return run_pipeline(CFG, engine=engine, gold_runner="auto")


def last_run() -> dict:
    df = q("select * from ops.pipeline_runs order by started_at desc limit 1")
    if df.empty:
        return {}
    row = df.iloc[0].to_dict()
    row["summary"] = json.loads(row.pop("summary_json"))
    return row


def kpis() -> dict:
    return q("select * from gold.gold_kpi_overview").iloc[0].to_dict()
