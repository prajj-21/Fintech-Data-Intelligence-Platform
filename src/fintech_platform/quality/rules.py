"""Declarative data-quality rules evaluated on Bronze (raw) and Silver layers.

Each rule returns the set of failing record keys so the Data Quality Center can
show both the aggregate score and concrete failing samples.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from fintech_platform.logging_utils import get_logger
from fintech_platform.pipeline.schemas import PRIMARY_KEYS

log = get_logger("quality")

RAW_CONTRACT: dict[str, dict[str, str]] = {
    "customers": {"customer_id": "str", "full_name": "str", "email": "str", "phone": "str", "country": "str",
                  "city": "str", "segment": "str", "kyc_status": "str", "risk_tier": "str", "signup_date": "date",
                  "preferred_currency": "str"},
    "merchants": {"merchant_id": "str", "merchant_name": "str", "merchant_category": "str",
                  "merchant_country": "str", "onboarded_date": "date"},
    "transactions": {"transaction_id": "str", "customer_id": "str", "merchant_id": "str", "merchant_category": "str",
                     "amount": "num", "currency": "str", "payment_method": "str", "channel": "str", "status": "str",
                     "created_at": "ts"},
    "gateway_records": {"gateway_ref": "str", "transaction_id": "str", "merchant_id": "str", "amount": "num",
                        "currency": "str", "mdr_fee": "num", "gateway_status": "str", "response_code": "str",
                        "gateway_name": "str", "payment_method": "str", "card_network": "str", "processed_at": "ts"},
    "ledger_records": {"ledger_entry_id": "str", "transaction_id": "str", "account_id": "str", "amount": "num",
                       "currency": "str", "entry_type": "str", "entry_status": "str", "posted_at": "ts"},
    "bank_settlements": {"settlement_id": "str", "transaction_id": "str", "bank_name": "str", "gross_amount": "num",
                         "bank_fee": "num", "currency": "str", "settlement_date": "date", "settlement_status": "str",
                         "net_amount": "num", "batch_id": "str"},
    "refunds": {"refund_id": "str", "transaction_id": "str", "customer_id": "str", "refund_amount": "num",
                "currency": "str", "reason": "str", "refund_status": "str", "requested_at": "ts", "processed_at": "ts"},
    "disputes": {"dispute_id": "str", "transaction_id": "str", "customer_id": "str", "disputed_amount": "num",
                 "currency": "str", "reason": "str", "dispute_status": "str", "opened_at": "date", "resolved_at": "date"},
}


@dataclass
class Rule:
    rule_id: str
    layer: str
    table_name: str
    column_name: str
    check_type: str
    description: str
    severity: str  # ERROR | WARN
    threshold: float  # max tolerated failure rate
    fn: Callable[[dict[str, dict[str, pd.DataFrame]]], tuple[pd.Series, int]]


def _keys(df: pd.DataFrame, mask: pd.Series, key: str) -> pd.Series:
    return df.loc[mask, key].astype(str) if key in df.columns else pd.Series(df.index[mask].astype(str))


def not_null(layer, table, col, key=None):
    def fn(d):
        df = d[layer][table]
        s = df[col]
        mask = s.isna() | (s.astype(str).str.strip() == "")
        return _keys(df, mask, key or PRIMARY_KEYS[table]), len(df)
    return fn


def unique(layer, table, col):
    def fn(d):
        df = d[layer][table]
        mask = df[col].duplicated(keep=False)
        return _keys(df, mask, col), len(df)
    return fn


def exact_duplicates(table):
    def fn(d):
        df = d["bronze"][table]
        mask = df["_record_hash"].duplicated(keep="first")
        return _keys(df, mask, PRIMARY_KEYS[table]), len(df)
    return fn


def custom(layer, table, key, predicate):
    def fn(d):
        df = d[layer][table]
        mask = predicate(df, d).fillna(False).astype(bool)
        return _keys(df, mask, key), len(df)
    return fn


def foreign_key(child, col, parent, parent_col):
    def fn(d):
        c, p = d["silver"][child], d["silver"][parent]
        mask = c[col].notna() & ~c[col].isin(p[parent_col])
        return _keys(c, mask, PRIMARY_KEYS[child]), len(c)
    return fn


def castable(table, col, kind):
    def fn(d):
        df = d["bronze"][table]
        s = df[col].astype(str).str.strip()
        present = s != ""
        if kind == "num":
            bad = pd.to_numeric(s.where(present), errors="coerce").isna() & present
        else:
            bad = pd.to_datetime(s.where(present), errors="coerce", format="mixed").isna() & present
        return _keys(df, bad, PRIMARY_KEYS[table]), len(df)
    return fn


def build_rules(cfg: dict) -> list[Rule]:
    currencies = set(cfg["fx_to_usd"])
    sla = int(cfg["reconciliation"]["settlement_sla_days"])
    rules: list[Rule] = []
    n = 0

    def add(layer, table, col, ctype, desc, sev, thr, fn):
        nonlocal n
        n += 1
        rules.append(Rule(f"DQ{n:03d}", layer, table, col, ctype, desc, sev, thr, fn))

    # --- Bronze: schema, castability, duplicates, completeness
    for table, spec in RAW_CONTRACT.items():
        add("bronze", table, "*", "SCHEMA", f"Raw file has the {len(spec)} contracted columns", "ERROR", 0.0,
            lambda d, t=table, s=spec: (pd.Series([c for c in s if c not in d["bronze"][t].columns], dtype=str),
                                        len(s)))
        for col, kind in spec.items():
            if kind in ("num", "ts", "date"):
                add("bronze", table, col, "TYPE_CAST", f"{col} parses as {'number' if kind == 'num' else 'date/time'}",
                    "ERROR", 0.0, castable(table, col, kind))
    for table in ("transactions", "gateway_records", "ledger_records", "bank_settlements"):
        add("bronze", table, "*", "DUPLICATE_ROWS", "No exact duplicate rows (ingestion replays)", "WARN", 0.0,
            exact_duplicates(table))
    add("bronze", "transactions", "amount", "NOT_NULL", "Transaction amount present in core DB", "ERROR", 0.001,
        not_null("bronze", "transactions", "amount"))
    add("bronze", "transactions", "merchant_category", "NOT_NULL", "Merchant category present", "WARN", 0.01,
        not_null("bronze", "transactions", "merchant_category"))
    add("bronze", "transactions", "channel", "NOT_NULL", "Channel present", "WARN", 0.05,
        not_null("bronze", "transactions", "channel"))
    for col in ("email", "phone"):
        add("bronze", "customers", col, "NOT_NULL", f"Customer {col} present", "WARN", 0.05,
            not_null("bronze", "customers", col))

    # --- Silver: keys, domains, referential integrity, financial logic
    for table, key in PRIMARY_KEYS.items():
        add("silver", table, key, "UNIQUE", f"{key} is unique", "ERROR", 0.0, unique("silver", table, key))
        add("silver", table, key, "NOT_NULL", f"{key} is not null", "ERROR", 0.0, not_null("silver", table, key, key))
    add("silver", "transactions", "status", "ACCEPTED_VALUES", "Status maps to canonical value set", "ERROR", 0.005,
        custom("silver", "transactions", "transaction_id", lambda df, d: ~df["status_valid"]))
    add("silver", "customers", "email", "FORMAT", "Email matches RFC-like pattern", "WARN", 0.05,
        custom("silver", "customers", "customer_id", lambda df, d: df["email"].notna() & ~df["email_valid"]))
    for table, col in (("transactions", "currency"), ("gateway_records", "currency"), ("ledger_records", "currency"),
                       ("bank_settlements", "currency")):
        add("silver", table, col, "ACCEPTED_VALUES", f"Currency in supported set {sorted(currencies)}", "ERROR", 0.0,
            custom("silver", table, PRIMARY_KEYS[table], lambda df, d: ~df["currency"].isin(currencies)))
    for table, col in (("transactions", "amount"), ("gateway_records", "amount"), ("ledger_records", "amount"),
                       ("bank_settlements", "gross_amount"), ("refunds", "refund_amount")):
        add("silver", table, col, "RANGE", f"{col} > 0", "ERROR", 0.0,
            custom("silver", table, PRIMARY_KEYS[table], lambda df, d, c=col: df[c].notna() & ~(df[c] > 0)))
    for child, col, parent, pcol in (("transactions", "customer_id", "customers", "customer_id"),
                                     ("transactions", "merchant_id", "merchants", "merchant_id"),
                                     ("gateway_records", "transaction_id", "transactions", "transaction_id"),
                                     ("ledger_records", "transaction_id", "transactions", "transaction_id"),
                                     ("bank_settlements", "transaction_id", "transactions", "transaction_id"),
                                     ("refunds", "transaction_id", "transactions", "transaction_id"),
                                     ("disputes", "transaction_id", "transactions", "transaction_id")):
        add("silver", child, col, "REFERENTIAL", f"{col} exists in {parent}", "ERROR", 0.0,
            foreign_key(child, col, parent, pcol))
    add("silver", "bank_settlements", "net_amount", "FINANCIAL_LOGIC", "net = gross - bank_fee (±0.01)", "ERROR", 0.0,
        custom("silver", "bank_settlements", "settlement_id",
               lambda df, d: (df["net_amount"] - (df["gross_amount"] - df["bank_fee"])).abs() > 0.011))
    add("silver", "refunds", "refund_amount", "FINANCIAL_LOGIC", "Refund ≤ original transaction amount", "ERROR", 0.0,
        custom("silver", "refunds", "refund_id",
               lambda df, d: df["refund_amount"] > df["transaction_id"].map(
                   d["silver"]["transactions"].set_index("transaction_id")["amount"]) + 0.01))
    add("silver", "bank_settlements", "settlement_date", "TIMELINESS", f"Settled within SLA (T+{sla})", "WARN", 0.01,
        custom("silver", "bank_settlements", "settlement_id",
               lambda df, d: (df["settlement_date"] - df["transaction_id"].map(
                   d["silver"]["transactions"].set_index("transaction_id")["created_date"])).dt.days > sla))
    add("silver", "transactions", "amount", "IMPUTATION", "Amount needed imputation from gateway", "WARN", 0.001,
        custom("silver", "transactions", "transaction_id", lambda df, d: df["amount_imputed"]))
    return rules


def run_quality(bronze: dict[str, pd.DataFrame], silver: dict[str, pd.DataFrame], cfg: dict,
                checked_at: pd.Timestamp, sample_size: int = 200) -> tuple[pd.DataFrame, pd.DataFrame]:
    data = {"bronze": bronze, "silver": silver}
    results, samples = [], []
    for rule in build_rules(cfg):
        try:
            failed, total = rule.fn(data)
            n_failed = int(len(failed))
            rate = n_failed / total if total else 0.0
            if rate <= rule.threshold:
                status = "PASS"
            else:
                status = "FAIL" if rule.severity == "ERROR" else "WARN"
            error = None
        except Exception as exc:  # a broken rule must never stop the pipeline silently
            log.exception("Rule %s crashed", rule.rule_id)
            failed, total, n_failed, rate, status, error = pd.Series(dtype=str), 0, 0, 0.0, "ERROR", str(exc)
        results.append({"rule_id": rule.rule_id, "layer": rule.layer, "table_name": rule.table_name,
                        "column_name": rule.column_name, "check_type": rule.check_type,
                        "description": rule.description, "severity": rule.severity, "threshold": rule.threshold,
                        "total_records": int(total), "failed_records": n_failed, "failure_rate": round(rate, 6),
                        "pass_rate": round(1 - rate, 6), "status": status, "error": error, "checked_at": checked_at})
        if n_failed:
            samples.append(pd.DataFrame({"rule_id": rule.rule_id, "record_key": failed.head(sample_size).astype(str).to_numpy()}))
    res = pd.DataFrame(results)
    smp = pd.concat(samples, ignore_index=True) if samples else pd.DataFrame(columns=["rule_id", "record_key"])
    log.info("Quality rules: %s", res["status"].value_counts().to_dict())
    return res, smp


def quality_score(results: pd.DataFrame) -> float:
    """Weighted pass-rate: ERROR rules weigh 2x WARN rules."""
    w = np.where(results["severity"] == "ERROR", 2.0, 1.0)
    return float(np.average(results["pass_rate"], weights=w))
