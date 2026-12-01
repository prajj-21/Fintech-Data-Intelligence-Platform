"""Shared fixtures: one small end-to-end pipeline run reused by many tests."""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fintech_platform.config import load_config, resolve_paths  # noqa: E402
from fintech_platform.pipeline.orchestrator import run_pipeline  # noqa: E402

SMALL = {
    "generation": {
        "n_customers": 600, "n_merchants": 80, "n_transactions": 3000, "days": 60,
        "patterns": {"high_value_txns": 10, "repeated_bursts": 6, "failed_payment_bursts": 5,
                     "abnormal_refund_customers": 5},
    }
}


@pytest.fixture(scope="session")
def small_cfg():
    return load_config(overrides=SMALL)


@pytest.fixture(scope="session")
def pipeline_run(small_cfg, tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("pipeline")
    summary = run_pipeline(small_cfg, data_dir=data_dir, engine="pandas", gold_runner="sql", regenerate=True)
    return {"summary": summary, "paths": resolve_paths(small_cfg, data_dir), "cfg": small_cfg}


@pytest.fixture(scope="session")
def wh(pipeline_run):
    con = duckdb.connect(str(pipeline_run["paths"].duckdb), read_only=True)
    yield con
    con.close()


@pytest.fixture(scope="session")
def truth(pipeline_run):
    gt = pipeline_run["paths"].ground_truth
    return {p.stem: pd.read_csv(p) for p in gt.glob("*.csv")}
