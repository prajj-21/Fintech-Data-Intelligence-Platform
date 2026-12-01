"""SILVER layer (PySpark engine).

Implements the same contract as the pandas engine with Spark DataFrame APIs so
the identical pipeline scales out on a cluster (e.g. Databricks). Bronze data is
handed over in-memory (spark.createDataFrame) so the engine works on local
Spark, classic Databricks clusters and Databricks serverless alike.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from fintech_platform.logging_utils import get_logger
from fintech_platform.pipeline.schemas import (
    PRIMARY_KEYS, SILVER_SCHEMA, TS_FORMATS, UPPER_COLS, conform,
)
from fintech_platform.pipeline.silver import EMAIL_RE, RENAMES, build_status_lookup

log = get_logger("silver_spark")
_JAVA_OPTS = ("--add-opens=java.base/java.nio=ALL-UNNAMED --add-opens=java.base/sun.nio.ch=ALL-UNNAMED "
              "--add-opens=java.base/java.lang=ALL-UNNAMED --add-opens=java.base/java.util=ALL-UNNAMED "
              "-Dio.netty.tryReflectionSetAccessible=true")


def spark_available() -> bool:
    try:
        import pyspark  # noqa: F401
        return True
    except ImportError:
        return False


def get_spark():
    """Reuse an active session (Databricks) or start a lightweight local one."""
    from pyspark.sql import SparkSession

    active = SparkSession.getActiveSession()
    if active is not None:
        spark = active
    else:
        spark = (SparkSession.builder.master("local[*]").appName("fintech-silver")
                 .config("spark.sql.shuffle.partitions", "8")
                 .config("spark.ui.enabled", "false")
                 .config("spark.sql.execution.arrow.pyspark.enabled", "true")
                 .config("spark.driver.memory", "2g")
                 # Arrow on Java 17/21 needs these module opens
                 .config("spark.driver.extraJavaOptions", _JAVA_OPTS)
                 .config("spark.executor.extraJavaOptions", _JAVA_OPTS)
                 .getOrCreate())
        spark.sparkContext.setLogLevel("ERROR")
        try:  # Spark 3.5's Arrow path is unsupported on Java 18+; avoid noisy fallbacks
            java_major = int(str(spark.sparkContext._jvm.System.getProperty("java.specification.version")).split(".")[0])
            if java_major >= 18:
                spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "false")
        except Exception:  # noqa: BLE001
            pass
    try:
        spark.conf.set("spark.sql.session.timeZone", "UTC")
    except Exception:  # some managed runtimes lock this setting
        log.warning("Could not set Spark session time zone to UTC")
    return spark


def _to_spark(spark, pdf: pd.DataFrame):
    from pyspark.sql.types import LongType, StringType, StructField, StructType

    pdf = pdf.drop(columns=[c for c in ("_ingested_at", "_source_file") if c in pdf.columns]).copy()
    fields = []
    for col in pdf.columns:
        if col == "_row_number":
            fields.append(StructField(col, LongType(), False))
        else:
            pdf[col] = pdf[col].astype(str)
            fields.append(StructField(col, StringType(), True))
    return spark.createDataFrame(pdf, schema=StructType(fields))


def _collect(spark, sdf) -> pd.DataFrame:
    """toPandas with Arrow, falling back to row-based collection.

    Arrow fast-path can fail on JVMs newer than Spark officially supports
    (e.g. Spark 3.5 on Java 21); results are identical either way.
    """
    try:
        return sdf.toPandas()
    except Exception as exc:  # noqa: BLE001
        log.warning("Arrow collection failed (%s); retrying without Arrow", type(exc).__name__)
        spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "false")
        return sdf.toPandas()


def _clean(name: str, sdf, lookup_map):
    from pyspark.sql import Window
    from pyspark.sql import functions as F

    for old, new in RENAMES.get(name, {}).items():
        sdf = sdf.withColumnRenamed(old, new)
    rows_in = sdf.count()
    w = Window.partitionBy("_record_hash").orderBy("_row_number")
    sdf = sdf.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn")
    after_exact = sdf.count()
    pk = PRIMARY_KEYS[name]
    w2 = Window.partitionBy(pk).orderBy("_row_number")
    sdf = sdf.withColumn("_rn", F.row_number().over(w2)).filter("_rn = 1").drop("_rn")
    rows_out = sdf.count()

    spec = SILVER_SCHEMA[name]
    raw_status = [c for c in ("status_raw", "gateway_status_raw") if c in sdf.columns]
    for col, typ in spec.items():
        if col not in sdf.columns:
            continue
        c = F.col(col)
        if col in raw_status:
            sdf = sdf.withColumn(col, F.when(c != "", c))
        elif typ == "str":
            t = F.trim(c)
            t = F.upper(t) if col in UPPER_COLS else t
            sdf = sdf.withColumn(col, F.when(t != "", t))
        elif typ == "float":
            sdf = sdf.withColumn(col, F.when(F.trim(c) != "", c).cast("double"))
        elif typ in ("ts", "date"):
            sdf = sdf.withColumn(col, F.to_timestamp(F.when(c != "", c), TS_FORMATS[(name, col)][1]))
    if name == "customers":
        sdf = sdf.withColumn("email", F.lower("email"))
        sdf = sdf.withColumn("email_valid", F.coalesce(F.col("email"), F.lit("")).rlike(EMAIL_RE))
    if name in ("transactions", "gateway_records"):
        raw_col, out_col = ("status_raw", "status") if name == "transactions" else ("gateway_status_raw", "gateway_status")
        key = F.upper(F.trim(F.coalesce(F.col(raw_col), F.lit(""))))
        sdf = sdf.withColumn(out_col, F.coalesce(lookup_map[key], F.lit("INVALID")))
        if name == "transactions":
            sdf = sdf.withColumn("status_valid", F.col("status") != "INVALID")
    stats = {"rows_in": rows_in, "exact_duplicates_removed": rows_in - after_exact,
             "key_conflicts_removed": after_exact - rows_out}
    return sdf, stats


def run_silver_spark(bronze: dict[str, pd.DataFrame], cfg: dict[str, Any], spark=None):
    from pyspark.sql import Window
    from pyspark.sql import functions as F

    spark = spark or get_spark()
    lookup = build_status_lookup(cfg["status_map"])
    lookup_map = F.create_map(*[F.lit(x) for kv in lookup.items() for x in kv])
    fx_map = F.create_map(*[F.lit(x) for kv in cfg["fx_to_usd"].items() for x in kv])

    sdfs, stats = {}, []
    for name in SILVER_SCHEMA:
        sdf, st = _clean(name, _to_spark(spark, bronze[name]), lookup_map)
        sdfs[name] = sdf
        stats.append({"table_name": name, **st})

    gw = sdfs["gateway_records"]
    w = Window.partitionBy("transaction_id").orderBy("processed_at", "gateway_ref")
    first_gw = (gw.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1")
                  .select("transaction_id", F.col("amount").alias("_gw_amount"),
                          F.col("gateway_status").alias("_gw_status")))
    m = sdfs["merchants"].select("merchant_id", F.col("merchant_category").alias("_m_cat"))
    tx = sdfs["transactions"].join(first_gw, "transaction_id", "left").join(m, "merchant_id", "left")
    tx = (tx.withColumn("amount_imputed", F.col("amount").isNull() & F.col("_gw_amount").isNotNull())
            .withColumn("amount", F.coalesce("amount", "_gw_amount"))
            .withColumn("merchant_category_imputed", F.col("merchant_category").isNull() & F.col("_m_cat").isNotNull())
            .withColumn("merchant_category", F.coalesce("merchant_category", "_m_cat"))
            .withColumn("status_resolved", F.when(F.col("status_valid"), F.col("status"))
                        .otherwise(F.coalesce(F.col("_gw_status"), F.lit("UNKNOWN"))))
            .withColumn("amount_usd", F.col("amount") * fx_map[F.col("currency")])
            .withColumn("created_date", F.to_timestamp(F.to_date("created_at"))))
    sdfs["transactions"] = tx

    out = {}
    for name, sdf in sdfs.items():
        cols = list(SILVER_SCHEMA[name]) + ["_source_system", "_batch_id", "_record_hash"]
        out[name] = conform(name, _collect(spark, sdf.select(*cols)))
    stats_df = pd.DataFrame(stats)
    stats_df["rows_out"] = stats_df["table_name"].map({k: len(v) for k, v in out.items()})
    log.info("Silver (spark) built: %s", dict(zip(stats_df["table_name"], stats_df["rows_out"])))
    return out, stats_df
