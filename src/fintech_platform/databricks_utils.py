"""Helpers for running on Databricks: publish warehouse tables as Delta tables in Unity Catalog."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from fintech_platform.logging_utils import get_logger

log = get_logger("databricks")
PUBLISH_SCHEMAS = ("silver", "recon", "analytics", "dq", "gold", "ops")


def _spark_safe(pdf: pd.DataFrame) -> pd.DataFrame:
    """Object columns -> pandas string dtype (keeps all-null columns typed as text)."""
    out = pdf.copy()
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].astype("string")
    return out


def to_spark(spark, pdf: pd.DataFrame):
    """pandas -> Spark with an explicit schema (no row-by-row type inference, nulls safe)."""
    from pyspark.sql import types as T

    pdf = _spark_safe(pdf)
    fields = []
    for col, dtype in pdf.dtypes.items():
        if pd.api.types.is_bool_dtype(dtype):
            st = T.BooleanType()
        elif pd.api.types.is_integer_dtype(dtype):
            st = T.LongType()
        elif pd.api.types.is_float_dtype(dtype):
            st = T.DoubleType()
        elif pd.api.types.is_datetime64_any_dtype(dtype):
            st = T.TimestampType()
        else:
            st = T.StringType()
        fields.append(T.StructField(str(col), st, True))
    obj = pdf.astype(object).where(pdf.notna(), None)
    rows = [tuple(v.to_pydatetime() if isinstance(v, pd.Timestamp) else v for v in r)
            for r in obj.itertuples(index=False, name=None)]
    return spark.createDataFrame(rows, schema=T.StructType(fields))


def publish_to_unity_catalog(spark, db_path: Path, target: str, schemas=PUBLISH_SCHEMAS) -> list[str]:
    """Write every table of the given DuckDB schemas to `<catalog>.<schema>.<layer>_<table>` as Delta.

    target: "<catalog>.<schema>", e.g. "main.fintech_intelligence" (schema is created if missing).
    """
    if target.count(".") != 1:
        raise ValueError("target must look like '<catalog>.<schema>'")
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {target}")
    con = duckdb.connect(str(db_path), read_only=True)
    written = []
    try:
        tables = con.execute("select schema_name, table_name from duckdb_tables() order by 1, 2").fetchall()
        for schema, table in tables:
            if schema not in schemas:
                continue
            pdf = con.execute(f"select * from {schema}.{table}").df()
            name = f"{target}.{schema}_{table}"
            to_spark(spark, pdf).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(name)
            written.append(name)
            log.info("Published %s (%d rows)", name, len(pdf))
    finally:
        con.close()
    return written
