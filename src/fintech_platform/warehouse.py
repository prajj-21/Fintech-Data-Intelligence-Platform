"""DuckDB warehouse helpers (single local analytical database)."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

SCHEMAS = ("bronze", "silver", "recon", "analytics", "dq", "gold", "ops")


def connect(db_path: Path, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path), read_only=read_only)
    if not read_only:
        for schema in SCHEMAS:
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    return con


def write_table(con: duckdb.DuckDBPyConnection, schema: str, name: str, df: pd.DataFrame) -> int:
    """Replace schema.name with the content of df. Returns row count."""
    con.register("_tmp_df", df)
    try:
        con.execute(f"CREATE OR REPLACE TABLE {schema}.{name} AS SELECT * FROM _tmp_df")
    finally:
        con.unregister("_tmp_df")
    return len(df)


def read_table(con: duckdb.DuckDBPyConnection, schema: str, name: str) -> pd.DataFrame:
    return con.execute(f"SELECT * FROM {schema}.{name}").df()


def table_exists(con: duckdb.DuckDBPyConnection, schema: str, name: str) -> bool:
    q = "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=? AND table_name=?"
    return con.execute(q, [schema, name]).fetchone()[0] > 0
