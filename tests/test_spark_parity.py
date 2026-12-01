"""The PySpark Silver engine must produce exactly the same output as pandas."""
import shutil

import pandas as pd
import pytest


def _spark_ok() -> bool:
    if shutil.which("java") is None:
        return False
    try:
        import pyspark  # noqa: F401
        return True
    except ImportError:
        return False


@pytest.mark.spark
@pytest.mark.skipif(not _spark_ok(), reason="PySpark/Java not available")
def test_spark_and_pandas_silver_identical(pipeline_run, small_cfg):
    from fintech_platform.pipeline.bronze import ingest
    from fintech_platform.pipeline.silver import run_silver_pandas
    from fintech_platform.pipeline.silver_spark import run_silver_spark

    bronze = ingest(pipeline_run["paths"].raw, "parity", pd.Timestamp("2026-01-01"))
    p, ps = run_silver_pandas(bronze, small_cfg)
    s, ss = run_silver_spark(bronze, small_cfg)
    for name in p:
        pd.testing.assert_frame_equal(p[name], s[name], obj=name)
    pd.testing.assert_frame_equal(ps, ss)
