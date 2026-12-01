#!/usr/bin/env python
"""One-command demo: build the whole platform, then open the dashboard.

    python run_demo.py                 # pandas Silver engine + dbt Gold + dashboard
    python run_demo.py --engine spark  # PySpark Silver engine (needs requirements-spark.txt + Java)
    python run_demo.py --no-app        # pipeline only
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from fintech_platform.config import load_config  # noqa: E402
from fintech_platform.pipeline.orchestrator import run_pipeline  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", default="pandas", choices=["pandas", "spark", "auto"])
    ap.add_argument("--gold-runner", default="auto", choices=["auto", "dbt", "sql"])
    ap.add_argument("--regenerate", action="store_true", help="regenerate the synthetic raw files")
    ap.add_argument("--no-app", action="store_true", help="do not launch the dashboard")
    ap.add_argument("--port", default="8501")
    args = ap.parse_args()

    summary = run_pipeline(load_config(), engine=args.engine, gold_runner=args.gold_runner, regenerate=args.regenerate)
    k = summary["kpis"]
    print("\n" + "=" * 68)
    print(f" Pipeline {summary['run_id']}  (Silver: {summary['engine']}, Gold: {summary['gold_runner']})")
    print(f" Transactions        {int(k['total_transactions']):>12,}")
    print(f" Processed value     USD {k['processed_value_usd']:>12,.2f}")
    print(f" Reconciliation rate {k['reconciliation_rate']:>12.2%}")
    print(f" Open exceptions     {int(k['open_exceptions']):>12,}")
    print(f" Anomaly flags       {int(k['anomaly_flags']):>12,}")
    print(f" Data quality score  {summary['quality_score']:>12.4f}")
    print("=" * 68 + "\n")
    if args.no_app:
        return 0
    print(f"Opening dashboard on http://localhost:{args.port}  (Ctrl+C to stop)")
    return subprocess.call([sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "main.py"),
                            "--server.port", args.port], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
