"""Command line entry point: `python -m fintech_platform.cli --help`."""
from __future__ import annotations

import argparse
import json
import sys

from fintech_platform.config import load_config
from fintech_platform.pipeline.orchestrator import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="FinTech Data Intelligence Platform pipeline")
    p.add_argument("--config", help="Path to settings.yaml")
    p.add_argument("--data-dir", help="Output folder (default: ./data or $FINTECH_DATA_DIR)")
    p.add_argument("--engine", default="pandas", choices=["pandas", "spark", "auto"], help="Silver engine")
    p.add_argument("--gold-runner", default="auto", choices=["auto", "dbt", "sql"])
    p.add_argument("--regenerate", action="store_true", help="Regenerate synthetic raw data")
    p.add_argument("--seed", type=int, help="Override random seed")
    p.add_argument("--transactions", type=int, help="Override number of transactions")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    overrides: dict = {"generation": {}}
    if args.seed is not None:
        overrides["generation"]["seed"] = args.seed
    if args.transactions is not None:
        overrides["generation"]["n_transactions"] = args.transactions
    cfg = load_config(args.config, overrides)
    summary = run_pipeline(cfg, args.data_dir, args.engine, args.gold_runner,
                           regenerate=args.regenerate or args.seed is not None or args.transactions is not None)
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
