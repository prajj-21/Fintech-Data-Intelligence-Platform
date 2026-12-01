"""SILVER layer (pandas engine): clean, standardise, de-duplicate and validate.

The PySpark engine in `silver_spark.py` implements the identical contract.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from fintech_platform.logging_utils import get_logger
from fintech_platform.pipeline.schemas import (
    LINEAGE, PRIMARY_KEYS, SILVER_SCHEMA, TS_FORMATS, UPPER_COLS, conform,
)

log = get_logger("silver")
EMAIL_RE = r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$"
RENAMES = {"transactions": {"status": "status_raw"}, "gateway_records": {"gateway_status": "gateway_status_raw"}}


def build_status_lookup(status_map: dict[str, list[str]]) -> dict[str, str]:
    return {variant.strip().upper(): canon for canon, variants in status_map.items() for variant in variants}


def normalize_status(raw: pd.Series, lookup: dict[str, str]) -> pd.Series:
    """Map messy status strings to canonical values; unmapped -> INVALID."""
    key = raw.fillna("").astype(str).str.strip().str.upper()
    return key.map(lookup).fillna("INVALID")


def _clean_text(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    for col in cols:
        s = df[col].astype(object).where(df[col].notna(), "").astype(str).str.strip()
        if col in UPPER_COLS:
            s = s.str.upper()
        df[col] = s.where(s != "", None)
    return df


def _dedupe(name: str, df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    rows_in = len(df)
    df = df.sort_values("_row_number", kind="mergesort").drop_duplicates("_record_hash", keep="first")
    exact = rows_in - len(df)
    pk = PRIMARY_KEYS[name]
    before = len(df)
    df = df.drop_duplicates(pk, keep="first")
    return df, {"rows_in": rows_in, "exact_duplicates_removed": exact, "key_conflicts_removed": before - len(df)}


def clean_table(name: str, bronze: pd.DataFrame, lookup: dict[str, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    df = bronze.rename(columns=RENAMES.get(name, {})).copy()
    df, stats = _dedupe(name, df)
    spec = SILVER_SCHEMA[name]
    raw_status_cols = [c for c in ("status_raw", "gateway_status_raw") if c in df.columns]
    text_cols = [c for c, t in spec.items() if t == "str" and c in df.columns and c not in raw_status_cols]
    df = _clean_text(df, text_cols)
    for col in raw_status_cols:
        df[col] = df[col].astype(object).where(df[col].astype(str) != "", None)
    for col, typ in spec.items():
        if col not in df.columns:
            continue
        if typ == "float":
            df[col] = pd.to_numeric(df[col].replace("", np.nan), errors="coerce")
        elif typ in ("ts", "date"):
            fmt = TS_FORMATS[(name, col)][0]
            df[col] = pd.to_datetime(df[col].replace("", None), format=fmt, errors="coerce")
    if name == "customers":
        df["email"] = df["email"].str.lower()
        df["email_valid"] = df["email"].fillna("").str.match(EMAIL_RE)
    if name == "transactions":
        df["status"] = normalize_status(df["status_raw"], lookup)
        df["status_valid"] = df["status"] != "INVALID"
    if name == "gateway_records":
        df["gateway_status"] = normalize_status(df["gateway_status_raw"], lookup)
    return df, stats


def enrich_transactions(tx: pd.DataFrame, gw: pd.DataFrame, merchants: pd.DataFrame,
                        fx: dict[str, float]) -> pd.DataFrame:
    """Cross-source repairs, each flagged for lineage (never silent)."""
    first_gw = (gw.sort_values(["processed_at", "gateway_ref"], kind="mergesort")
                  .drop_duplicates("transaction_id")[["transaction_id", "amount", "gateway_status"]]
                  .rename(columns={"amount": "_gw_amount", "gateway_status": "_gw_status"}))
    tx = tx.merge(first_gw, on="transaction_id", how="left")
    tx = tx.merge(merchants[["merchant_id", "merchant_category"]].rename(columns={"merchant_category": "_m_cat"}),
                  on="merchant_id", how="left")
    tx["amount_imputed"] = tx["amount"].isna() & tx["_gw_amount"].notna()
    tx["amount"] = tx["amount"].fillna(tx["_gw_amount"])
    tx["merchant_category_imputed"] = tx["merchant_category"].isna() & tx["_m_cat"].notna()
    tx["merchant_category"] = tx["merchant_category"].fillna(tx["_m_cat"])
    tx["status_resolved"] = np.where(tx["status_valid"], tx["status"],
                                     tx["_gw_status"].where(tx["_gw_status"].notna(), "UNKNOWN"))
    tx["amount_usd"] = (tx["amount"] * tx["currency"].map(fx)).round(2)
    tx["created_date"] = tx["created_at"].dt.normalize()
    return tx


def run_silver_pandas(bronze: dict[str, pd.DataFrame], cfg: dict[str, Any]) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    lookup = build_status_lookup(cfg["status_map"])
    cleaned, stats = {}, []
    for name in SILVER_SCHEMA:
        df, st = clean_table(name, bronze[name], lookup)
        cleaned[name] = df
        stats.append({"table_name": name, **st})
    cleaned["transactions"] = enrich_transactions(cleaned["transactions"], cleaned["gateway_records"],
                                                  cleaned["merchants"], cfg["fx_to_usd"])
    out = {}
    for name, df in cleaned.items():
        out[name] = conform(name, df)
    stats_df = pd.DataFrame(stats)
    stats_df["rows_out"] = stats_df["table_name"].map({k: len(v) for k, v in out.items()})
    log.info("Silver (pandas) built: %s", dict(zip(stats_df["table_name"], stats_df["rows_out"])))
    return out, stats_df


def fx_table(cfg: dict[str, Any]) -> pd.DataFrame:
    return pd.DataFrame({"currency": list(cfg["fx_to_usd"]), "usd_rate": list(cfg["fx_to_usd"].values())})


__all__ = ["run_silver_pandas", "normalize_status", "build_status_lookup", "fx_table", "LINEAGE"]
