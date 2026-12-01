"""Same seed -> identical data and identical results."""
import json

import pandas as pd

from fintech_platform.data_generation.generator import generate_raw_data
from fintech_platform.pipeline.orchestrator import run_pipeline


def test_generator_is_deterministic(small_cfg, tmp_path):
    a = generate_raw_data(small_cfg, tmp_path / "a")
    b = generate_raw_data(small_cfg, tmp_path / "b")
    assert a["sha256"] == b["sha256"]
    other = dict(small_cfg, generation={**small_cfg["generation"], "seed": 7})
    c = generate_raw_data(other, tmp_path / "c")
    assert a["sha256"]["transactions.csv"] != c["sha256"]["transactions.csv"]


def test_generator_meets_volume_requirement(pipeline_run):
    m = json.loads((pipeline_run["paths"].raw / "manifest.json").read_text())
    assert m["row_counts"]["transactions"] >= 3000  # small test config; default config produces 50,000


def test_pipeline_rerun_produces_identical_outputs(pipeline_run, wh, tmp_path):
    import duckdb
    run_pipeline(pipeline_run["cfg"], data_dir=pipeline_run["paths"].data_dir.parent / (pipeline_run["paths"].data_dir.name + "_rerun"),
                 engine="pandas", gold_runner="sql", regenerate=True)
    other = duckdb.connect(str(pipeline_run["paths"].data_dir.parent / (pipeline_run["paths"].data_dir.name + "_rerun")
                               / "warehouse" / "fintech.duckdb"), read_only=True)
    for table, key in [("recon.reconciliation_results", "transaction_id"), ("analytics.anomalies", "anomaly_id"),
                       ("gold.gold_daily_transaction_summary", "txn_date"), ("gold.gold_kpi_overview", None),
                       ("gold.business_insights", "insight_id")]:
        a, b = wh.execute(f"select * from {table}").df(), other.execute(f"select * from {table}").df()
        drop = [c for c in ("run_id",) if c in a.columns]
        a, b = a.drop(columns=drop), b.drop(columns=drop)
        if key:
            a, b = a.sort_values(key).reset_index(drop=True), b.sort_values(key).reset_index(drop=True)
        pd.testing.assert_frame_equal(a, b, check_dtype=False)
    other.close()
