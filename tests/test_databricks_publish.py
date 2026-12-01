"""Delta/Unity Catalog publisher, exercised against a local Spark catalog."""
import shutil

import pytest

from fintech_platform.databricks_utils import _spark_safe, publish_to_unity_catalog


def _spark_ok():
    try:
        import pyspark  # noqa: F401
        return shutil.which("java") is not None
    except ImportError:
        return False


def test_target_validation():
    with pytest.raises(ValueError):
        publish_to_unity_catalog(None, None, "no_dot_here")


def test_all_null_object_columns_become_strings():
    import pandas as pd
    out = _spark_safe(pd.DataFrame({"a": [None, None], "b": [1, 2]}))
    assert str(out["a"].dtype) == "string" and out["b"].dtype == "int64"


@pytest.mark.spark
@pytest.mark.skipif(not _spark_ok(), reason="PySpark/Java not available")
def test_publish_gold_and_dq_tables(pipeline_run, tmp_path):
    from pyspark.sql import SparkSession
    from fintech_platform.pipeline.silver_spark import get_spark
    spark = get_spark()
    names = publish_to_unity_catalog(spark, pipeline_run["paths"].duckdb, "spark_catalog.fdip_test", schemas=("gold", "dq"))
    assert "spark_catalog.fdip_test.gold_gold_kpi_overview" in names
    assert spark.table("spark_catalog.fdip_test.dq_rule_results").count() > 50
    assert isinstance(SparkSession.getActiveSession(), SparkSession)
    spark.sql("DROP SCHEMA IF EXISTS spark_catalog.fdip_test CASCADE")
