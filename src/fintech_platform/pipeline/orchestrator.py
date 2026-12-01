"""End-to-end pipeline orchestration: Raw → Bronze → Silver → Recon/Anomaly/DQ → Gold → Insights."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from fintech_platform.anomaly.detector import AnomalyDetector
from fintech_platform.config import Paths, load_config, resolve_paths
from fintech_platform.data_generation.generator import RAW_FILES, generate_raw_data
from fintech_platform.insights.engine import InsightEngine
from fintech_platform.logging_utils import get_logger
from fintech_platform.pipeline import bronze as bronze_layer
from fintech_platform.pipeline.gold import build_gold
from fintech_platform.pipeline.silver import fx_table, run_silver_pandas
from fintech_platform.quality.rules import quality_score, run_quality
from fintech_platform.reconciliation.engine import MatchingRules, ReconciliationEngine, summarise
from fintech_platform.warehouse import connect, write_table

log = get_logger("pipeline")


class StepTracker:
    def __init__(self, run_id: str):
        self.run_id, self.rows = run_id, []

    def run(self, step: str, layer: str, fn, *args, **kwargs):
        start = time.perf_counter()
        log.info("▶ [%s] %s", layer, step)
        try:
            result = fn(*args, **kwargs)
            status, err = "SUCCESS", None
            return result
        except Exception as exc:
            status, err = "FAILED", f"{type(exc).__name__}: {exc}"
            log.exception("✖ step %s failed", step)
            raise
        finally:
            dur = round(time.perf_counter() - start, 3)
            self.rows.append({"run_id": self.run_id, "step": step, "layer": layer, "status": status,
                              "duration_seconds": dur, "error": err, "finished_at": datetime.now(timezone.utc).replace(tzinfo=None)})
            if status == "SUCCESS":
                log.info("✔ [%s] %s (%.2fs)", layer, step, dur)


def _publish(staging: Paths, final: Paths) -> None:
    try:
        os.replace(staging.duckdb, final.duckdb)
    except PermissionError as exc:  # Windows keeps open files locked
        raise RuntimeError(f"Could not replace {final.duckdb}: close the dashboard and re-run.") from exc
    Path(str(final.duckdb) + ".wal").unlink(missing_ok=True)
    log.info("Published warehouse -> %s", final.duckdb)


def _resolve_engine(engine: str) -> str:
    if engine not in ("auto", "pandas", "spark"):
        raise ValueError(f"Unknown engine {engine}")
    if engine == "auto":
        from fintech_platform.pipeline.silver_spark import spark_available
        return "spark" if spark_available() else "pandas"
    return engine


def run_pipeline(cfg: dict[str, Any] | None = None, data_dir: str | Path | None = None, engine: str = "pandas",
                 gold_runner: str = "auto", regenerate: bool = False, spark=None) -> dict[str, Any]:
    cfg = cfg or load_config()
    final_paths: Paths = resolve_paths(cfg, data_dir).ensure()
    # Build into a staging DB and swap atomically, so a running dashboard (read lock) never blocks a rebuild.
    paths = final_paths.staging()
    for stale in (paths.duckdb, Path(str(paths.duckdb) + ".wal")):
        stale.unlink(missing_ok=True)
    engine = _resolve_engine(engine)
    run_started = datetime.now(timezone.utc).replace(tzinfo=None)
    run_id = run_started.strftime("run_%Y%m%dT%H%M%S")
    tracker = StepTracker(run_id)
    log.info("Pipeline %s | engine=%s | data_dir=%s", run_id, engine, paths.data_dir)

    # 0. Raw data
    if regenerate or not all((paths.raw / f).exists() for f in RAW_FILES.values()):
        tracker.run("generate_synthetic_sources", "raw", generate_raw_data, cfg, paths.raw)
    manifest = json.loads((paths.raw / "manifest.json").read_text())

    # 1. Bronze
    bronze = tracker.run("ingest_raw_files", "bronze", bronze_layer.ingest, paths.raw, run_id, pd.Timestamp(run_started))
    con = connect(paths.duckdb)
    try:
        tracker.run("persist_bronze", "bronze", lambda: [write_table(con, "bronze", n, d) for n, d in bronze.items()])

        # 2. Silver
        if engine == "spark":
            from fintech_platform.pipeline.silver_spark import run_silver_spark
            silver, stats = tracker.run("clean_standardise_dedupe (PySpark)", "silver", run_silver_spark, bronze, cfg, spark)
        else:
            silver, stats = tracker.run("clean_standardise_dedupe (pandas)", "silver", run_silver_pandas, bronze, cfg)

        def persist_silver():
            for name, df in silver.items():
                write_table(con, "silver", name, df)
                df.to_parquet(paths.silver / f"{name}.parquet", index=False)
            write_table(con, "silver", "fx_rates", fx_table(cfg))
            write_table(con, "ops", "silver_stats", stats.assign(run_id=run_id, engine=engine))
        tracker.run("persist_silver (duckdb + parquet)", "silver", persist_silver)

        # 3. Reconciliation
        rules = MatchingRules.from_config(cfg)
        recon = tracker.run("three_way_reconciliation", "recon", ReconciliationEngine(rules).run, silver["transactions"],
                            silver["gateway_records"], silver["ledger_records"], silver["bank_settlements"],
                            cfg["fx_to_usd"], run_id)
        write_table(con, "recon", "reconciliation_results", recon)
        write_table(con, "recon", "reconciliation_summary", summarise(recon))
        write_table(con, "recon", "matching_rules", pd.DataFrame([{**rules.__dict__, "priority": " > ".join(rules.priority)}]))

        # 4. Anomalies
        anomalies = tracker.run("anomaly_detection", "analytics", AnomalyDetector(cfg).run, silver["transactions"],
                                silver["customers"], silver["refunds"], recon)
        write_table(con, "analytics", "anomalies", anomalies)

        # 5. Data quality
        dq_res, dq_samples = tracker.run("data_quality_rules", "dq", run_quality, bronze, silver, cfg, pd.Timestamp(run_started))
        write_table(con, "dq", "rule_results", dq_res)
        write_table(con, "dq", "failed_samples", dq_samples)
    finally:
        con.close()

    # 6. Gold (dbt needs exclusive access to the database file)
    used_runner = tracker.run("dbt_gold_models", "gold", build_gold, paths, gold_runner)

    # 7. Insights + run metadata
    con = connect(paths.duckdb)
    try:
        insights = tracker.run("business_insights", "gold", InsightEngine(con, cfg).run)
        write_table(con, "gold", "business_insights", insights)
        kpi = con.execute("select * from gold.gold_kpi_overview").df().iloc[0].to_dict()
        summary = {
            "run_id": run_id, "engine": engine, "gold_runner": used_runner, "seed": manifest["seed"],
            "as_of_date": manifest["as_of_date"], "data_dir": str(paths.data_dir),
            "quality_score": round(quality_score(dq_res), 4),
            "kpis": {k: (float(v) if isinstance(v, (int, float)) else str(v)) for k, v in kpi.items()},
            "recon_status_counts": recon["recon_status"].value_counts().to_dict(),
            "anomaly_counts": anomalies["anomaly_type"].value_counts().to_dict(),
            "dq_status_counts": dq_res["status"].value_counts().to_dict(),
        }
        steps = pd.DataFrame(tracker.rows)
        write_table(con, "ops", "pipeline_steps", steps)
        write_table(con, "ops", "pipeline_runs", pd.DataFrame([{
            "run_id": run_id, "started_at": run_started, "engine": engine, "gold_runner": used_runner,
            "seed": manifest["seed"], "as_of_date": manifest["as_of_date"], "status": "SUCCESS",
            "total_seconds": float(steps["duration_seconds"].sum()), "summary_json": json.dumps(summary, default=str),
        }]))
    finally:
        con.close()
    _publish(paths, final_paths)
    summary["data_dir"] = str(final_paths.data_dir)
    (paths.warehouse_dir / "last_run.json").write_text(json.dumps(summary, indent=2, default=str))
    log.info("Pipeline finished: reconciliation_rate=%.4f quality_score=%.4f",
             summary["kpis"]["reconciliation_rate"], summary["quality_score"])
    return summary
