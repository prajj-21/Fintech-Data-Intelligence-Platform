"""BRONZE layer: land raw files untouched (all columns as text) + audit metadata."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

from fintech_platform.data_generation.generator import RAW_FILES
from fintech_platform.logging_utils import get_logger

log = get_logger("bronze")

SOURCE_SYSTEMS = {
    "customers": "CORE_CUSTOMER_DB", "merchants": "CORE_CUSTOMER_DB", "transactions": "CORE_CUSTOMER_DB",
    "gateway_records": "PAYMENT_GATEWAY", "ledger_records": "INTERNAL_LEDGER",
    "bank_settlements": "BANK_SETTLEMENT", "refunds": "CORE_CUSTOMER_DB", "disputes": "DISPUTE_MANAGEMENT",
}


def _to_text(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value)


def read_raw_file(path: Path) -> pd.DataFrame:
    """Read CSV / JSON-lines / JSON array preserving every value as text."""
    if not path.exists():
        raise FileNotFoundError(f"Raw source file missing: {path}")
    if path.suffix == ".csv":
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    if path.suffix == ".jsonl":
        records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    elif path.suffix == ".json":
        records = json.loads(path.read_text())
    else:
        raise ValueError(f"Unsupported raw format: {path.suffix}")
    df = pd.DataFrame.from_records(records)
    return df.apply(lambda col: col.map(_to_text))


def ingest(raw_dir: Path, batch_id: str, ingested_at: pd.Timestamp) -> dict[str, pd.DataFrame]:
    bronze = {}
    for name, fname in RAW_FILES.items():
        df = read_raw_file(raw_dir / fname)
        data_cols = list(df.columns)
        joined = df[data_cols].agg("\x1f".join, axis=1)
        df["_record_hash"] = [hashlib.sha256(v.encode()).hexdigest()[:32] for v in joined]
        df["_source_system"] = SOURCE_SYSTEMS[name]
        df["_source_file"] = fname
        df["_batch_id"] = batch_id
        df["_ingested_at"] = ingested_at
        df["_row_number"] = range(1, len(df) + 1)
        bronze[name] = df
        log.info("bronze.%-17s %7d rows  (%s, %s)", name, len(df), SOURCE_SYSTEMS[name], fname)
    return bronze
