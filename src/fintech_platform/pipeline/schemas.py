"""Silver-layer data contracts shared by the pandas and PySpark engines.

Both engines must emit exactly these columns/types; `conform` enforces it so
outputs are directly comparable (see tests/test_spark_parity.py).
"""
from __future__ import annotations

import pandas as pd

LINEAGE = {"_source_system": "str", "_batch_id": "str", "_record_hash": "str"}

SILVER_SCHEMA: dict[str, dict[str, str]] = {
    "customers": {
        "customer_id": "str", "full_name": "str", "email": "str", "email_valid": "bool", "phone": "str",
        "country": "str", "city": "str", "segment": "str", "kyc_status": "str", "risk_tier": "str",
        "signup_date": "date", "preferred_currency": "str",
    },
    "merchants": {
        "merchant_id": "str", "merchant_name": "str", "merchant_category": "str",
        "merchant_country": "str", "onboarded_date": "date",
    },
    "transactions": {
        "transaction_id": "str", "customer_id": "str", "merchant_id": "str", "merchant_category": "str",
        "merchant_category_imputed": "bool", "amount": "float", "amount_imputed": "bool", "currency": "str",
        "amount_usd": "float", "payment_method": "str", "channel": "str", "status_raw": "str", "status": "str",
        "status_valid": "bool", "status_resolved": "str", "created_at": "ts", "created_date": "date",
    },
    "gateway_records": {
        "gateway_ref": "str", "transaction_id": "str", "merchant_id": "str", "amount": "float", "currency": "str",
        "mdr_fee": "float", "gateway_status_raw": "str", "gateway_status": "str", "response_code": "str",
        "gateway_name": "str", "payment_method": "str", "card_network": "str", "processed_at": "ts",
    },
    "ledger_records": {
        "ledger_entry_id": "str", "transaction_id": "str", "account_id": "str", "amount": "float",
        "currency": "str", "entry_type": "str", "entry_status": "str", "posted_at": "ts",
    },
    "bank_settlements": {
        "settlement_id": "str", "transaction_id": "str", "bank_name": "str", "batch_id": "str",
        "gross_amount": "float", "bank_fee": "float", "net_amount": "float", "currency": "str",
        "settlement_date": "date", "settlement_status": "str",
    },
    "refunds": {
        "refund_id": "str", "transaction_id": "str", "customer_id": "str", "refund_amount": "float",
        "currency": "str", "reason": "str", "refund_status": "str", "requested_at": "ts", "processed_at": "ts",
    },
    "disputes": {
        "dispute_id": "str", "transaction_id": "str", "customer_id": "str", "disputed_amount": "float",
        "currency": "str", "reason": "str", "dispute_status": "str", "opened_at": "date", "resolved_at": "date",
    },
}

PRIMARY_KEYS = {
    "customers": "customer_id", "merchants": "merchant_id", "transactions": "transaction_id",
    "gateway_records": "gateway_ref", "ledger_records": "ledger_entry_id", "bank_settlements": "settlement_id",
    "refunds": "refund_id", "disputes": "dispute_id",
}

# Raw timestamp formats per source column: (python strptime, Spark pattern)
TS_FORMATS = {
    ("customers", "signup_date"): ("%Y-%m-%d", "yyyy-MM-dd"),
    ("merchants", "onboarded_date"): ("%Y-%m-%d", "yyyy-MM-dd"),
    ("transactions", "created_at"): ("%Y-%m-%dT%H:%M:%S", "yyyy-MM-dd'T'HH:mm:ss"),
    ("gateway_records", "processed_at"): ("%Y-%m-%dT%H:%M:%SZ", "yyyy-MM-dd'T'HH:mm:ss'Z'"),
    ("ledger_records", "posted_at"): ("%Y-%m-%d %H:%M:%S", "yyyy-MM-dd HH:mm:ss"),
    ("bank_settlements", "settlement_date"): ("%Y-%m-%d", "yyyy-MM-dd"),
    ("refunds", "requested_at"): ("%Y-%m-%d %H:%M:%S", "yyyy-MM-dd HH:mm:ss"),
    ("refunds", "processed_at"): ("%Y-%m-%d %H:%M:%S", "yyyy-MM-dd HH:mm:ss"),
    ("disputes", "opened_at"): ("%Y-%m-%d", "yyyy-MM-dd"),
    ("disputes", "resolved_at"): ("%Y-%m-%d", "yyyy-MM-dd"),
}

# Columns that are plain trimmed text (empty string -> NULL), optionally upper-cased
UPPER_COLS = {"currency", "payment_method", "channel", "segment", "kyc_status", "risk_tier", "country",
              "merchant_category", "merchant_country", "reason", "refund_status", "dispute_status",
              "settlement_status", "entry_status", "entry_type", "card_network"}


def conform(name: str, df: pd.DataFrame) -> pd.DataFrame:
    """Select columns in contract order and coerce dtypes deterministically."""
    spec = {**SILVER_SCHEMA[name], **LINEAGE}
    missing = [c for c in spec if c not in df.columns]
    if missing:
        raise ValueError(f"silver.{name} is missing contract columns: {missing}")
    out = df[list(spec)].copy()
    for col, typ in spec.items():
        if typ == "str":
            out[col] = out[col].astype(object).where(out[col].notna(), None)
        elif typ == "float":
            out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64").round(2)
        elif typ == "bool":
            out[col] = out[col].astype(object).where(out[col].notna(), False).astype(bool)
        elif typ == "ts":
            out[col] = pd.to_datetime(out[col]).astype("datetime64[ns]")
        elif typ == "date":
            out[col] = pd.to_datetime(out[col]).dt.normalize().astype("datetime64[ns]")
    return out.sort_values(PRIMARY_KEYS[name], kind="mergesort").reset_index(drop=True)
