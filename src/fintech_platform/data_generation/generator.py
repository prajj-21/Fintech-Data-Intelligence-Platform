"""Reproducible synthetic data generator for the four financial source systems.

Produces raw files exactly as each source system would hand them over
(mixed formats, messy statuses, nulls, replayed rows) plus a ground-truth
folder that records every injected issue so tests can verify accuracy.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from faker import Faker

from fintech_platform.logging_utils import get_logger

log = get_logger("generator")

COUNTRIES = {  # code: (currency, weight)
    "IN": ("INR", 0.36), "US": ("USD", 0.22), "GB": ("GBP", 0.12),
    "DE": ("EUR", 0.12), "SG": ("SGD", 0.09), "AE": ("AED", 0.09),
}
CATEGORIES = {  # category: (weight, amount multiplier)
    "GROCERY": (0.18, 0.7), "FOOD_DELIVERY": (0.16, 0.45), "ELECTRONICS": (0.08, 4.0),
    "TRAVEL": (0.07, 5.0), "UTILITIES": (0.12, 1.2), "FASHION": (0.11, 1.4),
    "GAMING": (0.07, 0.5), "HEALTHCARE": (0.06, 1.8), "EDUCATION": (0.05, 3.0),
    "SUBSCRIPTIONS": (0.10, 0.3),
}
SEGMENTS = {"RETAIL": (0.85, 1.0), "SME": (0.12, 3.0), "CORPORATE": (0.03, 10.0)}
METHODS = {  # method: (fail prob multiplier, MDR fee charged to merchant, bank/scheme cost)
    "CARD": (1.10, 0.0200, 0.0140), "UPI": (0.75, 0.0040, 0.0010),
    "WALLET": (0.65, 0.0150, 0.0090), "BANK_TRANSFER": (1.45, 0.0060, 0.0020),
}
GATEWAYS = {"CARD": "PayFlow", "UPI": "NovaPay", "WALLET": "NovaPay", "BANK_TRANSFER": "ClearRail"}
BANKS = {
    "INR": ["Meridian Bank", "Indus Clearing"], "USD": ["Northbridge Bank", "Atlas Clearing"],
    "GBP": ["Harbor Trust"], "EUR": ["Atlas Clearing", "Rhein Settlement"],
    "SGD": ["Harbor Trust"], "AED": ["Gulfstream Bank"],
}
STATUS_VARIANTS = {
    "SUCCESS": (["SUCCESS", "success", "Success", " SUCCESS ", "SUCCEEDED", "COMPLETED", "approved"],
                [0.70, 0.08, 0.05, 0.04, 0.05, 0.05, 0.03]),
    "FAILED": (["FAILED", "failed", "FAIL", "DECLINED", "Error"], [0.70, 0.10, 0.08, 0.08, 0.04]),
}
INVALID_STATUSES = ["UNKNOWN", "???", "PENDNG", "ERR_99", "N/A", "SUCCES"]
REFUND_REASONS = ["PRODUCT_RETURN", "SERVICE_ISSUE", "CUSTOMER_REQUEST", "DUPLICATE_PAYMENT", "ORDER_CANCELLED"]
DISPUTE_REASONS = ["FRAUD_CLAIM", "ITEM_NOT_RECEIVED", "NOT_AS_DESCRIBED", "SUBSCRIPTION_CANCELLED"]

RAW_FILES = {
    "customers": "customers.csv",
    "merchants": "merchants.csv",
    "transactions": "transactions.csv",
    "gateway_records": "gateway_records.jsonl",
    "ledger_records": "ledger_records.csv",
    "bank_settlements": "bank_settlements.csv",
    "refunds": "refunds.csv",
    "disputes": "disputes.json",
}


def _choice(rng: np.random.Generator, options: dict | list, size: int, weights=None) -> np.ndarray:
    keys = list(options)
    if weights is None and isinstance(options, dict):
        weights = [v[0] if isinstance(v, tuple) else v for v in options.values()]
    p = np.asarray(weights, dtype=float) if weights is not None else None
    if p is not None:
        p = p / p.sum()
    return rng.choice(keys, size=size, p=p)


def _n(rate: float, base: int) -> int:
    return max(2, int(round(rate * base)))


def _iso(ts: pd.Series, fmt: str) -> pd.Series:
    return ts.dt.strftime(fmt)


class SyntheticDataGenerator:
    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg
        self.g = cfg["generation"]
        self.seed = int(self.g["seed"])
        self.rng = np.random.default_rng(self.seed)
        Faker.seed(self.seed)
        self.fake = Faker("en_US")
        self.fake.seed_instance(self.seed)
        self.fx = cfg["fx_to_usd"]
        self.start = pd.Timestamp(self.g["start_date"])
        self.days = int(self.g["days"])
        self.as_of = self.start + pd.Timedelta(days=self.days + 21)
        self.truth: dict[str, pd.DataFrame] = {}

    # ------------------------------------------------------------------ master data
    def customers(self) -> pd.DataFrame:
        n = int(self.g["n_customers"])
        rng = self.rng
        names = [self.fake.name() for _ in range(n)]
        country = _choice(rng, {k: v[1] for k, v in COUNTRIES.items()}, n)
        slugs = [re.sub(r"[^a-z.]", "", nm.lower().replace(" ", ".")) for nm in names]
        domains = _choice(rng, ["gmail.com", "outlook.com", "yahoo.com", "proton.me"], n, [5, 3, 2, 1])
        df = pd.DataFrame({
            "customer_id": [f"C{i:06d}" for i in range(1, n + 1)],
            "full_name": names,
            "email": [f"{s}{i % 97}@{d}" for i, (s, d) in enumerate(zip(slugs, domains))],
            "phone": [self.fake.msisdn() for _ in range(n)],
            "country": country,
            "city": [self.fake.city() for _ in range(n)],
            "segment": _choice(rng, {k: v[0] for k, v in SEGMENTS.items()}, n),
            "kyc_status": _choice(rng, ["VERIFIED", "PENDING", "REJECTED"], n, [0.93, 0.05, 0.02]),
            "risk_tier": _choice(rng, ["LOW", "MEDIUM", "HIGH"], n, [0.70, 0.25, 0.05]),
            "signup_date": (self.start - pd.to_timedelta(rng.integers(30, 1500, n), unit="D")).strftime("%Y-%m-%d"),
        })
        df["preferred_currency"] = df["country"].map({k: v[0] for k, v in COUNTRIES.items()})
        return df

    def merchants(self) -> pd.DataFrame:
        n = int(self.g["n_merchants"])
        rng = self.rng
        return pd.DataFrame({
            "merchant_id": [f"M{i:05d}" for i in range(1, n + 1)],
            "merchant_name": [self.fake.company() for _ in range(n)],
            "merchant_category": _choice(rng, {k: v[0] for k, v in CATEGORIES.items()}, n),
            "merchant_country": _choice(rng, {k: v[1] for k, v in COUNTRIES.items()}, n),
            "onboarded_date": (self.start - pd.to_timedelta(rng.integers(60, 2000, n), unit="D")).strftime("%Y-%m-%d"),
        })

    # ------------------------------------------------------------------ transactions
    def _random_times(self, size: int) -> pd.Series:
        rng = self.rng
        hour_w = np.array([1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 8, 8, 9, 9, 8, 8, 8, 9, 10, 10, 9, 7, 4, 2], float)
        day = rng.integers(0, self.days, size)
        hour = rng.choice(24, size=size, p=hour_w / hour_w.sum())
        secs = rng.integers(0, 3600, size)
        return pd.Series(self.start + pd.to_timedelta(day * 86400 + hour * 3600 + secs, unit="s"))

    def _amounts_local(self, seg: np.ndarray, cat: np.ndarray, currency: np.ndarray) -> np.ndarray:
        seg_mult = np.vectorize(lambda s: SEGMENTS[s][1])(seg)
        cat_mult = np.vectorize(lambda c: CATEGORIES[c][1])(cat)
        usd = self.rng.lognormal(np.log(38), 0.85, len(seg)) * seg_mult * cat_mult
        fx = np.vectorize(lambda c: self.fx[c])(currency)
        return np.round(np.maximum(usd, 0.5) / fx, 2)

    def transactions(self, customers: pd.DataFrame, merchants: pd.DataFrame) -> pd.DataFrame:
        rng = self.rng
        p = self.g["patterns"]
        n_total = int(self.g["n_transactions"])
        rep_sizes = rng.integers(3, 6, int(p["repeated_bursts"]))
        fail_sizes = rng.integers(4, 8, int(p["failed_payment_bursts"]))
        n_base = n_total - int(rep_sizes.sum()) - int(fail_sizes.sum())

        activity = rng.gamma(0.8, 1.0, len(customers))
        cidx = rng.choice(len(customers), n_base, p=activity / activity.sum())
        midx = rng.integers(0, len(merchants), n_base)
        c = customers.iloc[cidx].reset_index(drop=True)
        m = merchants.iloc[midx].reset_index(drop=True)
        df = pd.DataFrame({
            "customer_id": c["customer_id"], "merchant_id": m["merchant_id"],
            "merchant_category": m["merchant_category"], "currency": c["preferred_currency"],
            "country": c["country"], "segment": c["segment"],
        })
        df["created_at"] = self._random_times(n_base)
        df["amount"] = self._amounts_local(df["segment"].to_numpy(), df["merchant_category"].to_numpy(),
                                           df["currency"].to_numpy())
        method = _choice(rng, ["CARD", "WALLET", "BANK_TRANSFER"], n_base, [0.62, 0.20, 0.18])
        is_in = (df["country"] == "IN").to_numpy()
        method[is_in] = _choice(rng, ["UPI", "CARD", "WALLET", "BANK_TRANSFER"], int(is_in.sum()), [0.52, 0.28, 0.12, 0.08])
        df["payment_method"] = method
        df["channel"] = _choice(rng, ["MOBILE", "WEB", "POS", "API"], n_base, [0.50, 0.33, 0.12, 0.05])
        fail_p = float(self.g["failure_rate"]) * df["payment_method"].map(lambda x: METHODS[x][0]).to_numpy()
        df["status"] = np.where(rng.random(n_base) < fail_p, "FAILED", "SUCCESS")
        df["pattern"] = ""

        # --- high value outliers (successful)
        hv = rng.choice(np.flatnonzero(df["status"].to_numpy() == "SUCCESS"), int(p["high_value_txns"]), replace=False)
        # anchor to the peer group's typical amount so every injected case is genuinely extreme
        typical_usd = 38.0 * df.loc[hv, "segment"].map(lambda s: SEGMENTS[s][1]) * \
            df.loc[hv, "merchant_category"].map(lambda c: CATEGORIES[c][1])
        fx_hv = df.loc[hv, "currency"].map(self.fx)
        df.loc[hv, "amount"] = np.round(typical_usd * rng.uniform(30, 60, len(hv)) / fx_hv, 2)
        df.loc[hv, "pattern"] = "HIGH_VALUE"

        extra = []
        # --- repeated identical transactions within minutes
        for size in rep_sizes:
            row = df.iloc[int(rng.integers(0, n_base))]
            t0 = self._random_times(1).iloc[0]
            gaps = np.cumsum(rng.integers(20, 200, size))
            for k in range(size):
                r = row.copy()
                r["created_at"] = t0 + pd.Timedelta(seconds=int(gaps[k]))
                r["status"], r["pattern"], r["channel"] = "SUCCESS", "REPEATED", "API"
                extra.append(r)
        # --- bursts of failed payments
        for size in fail_sizes:
            row = df.iloc[int(rng.integers(0, n_base))]
            t0 = self._random_times(1).iloc[0]
            gaps = np.cumsum(rng.integers(60, 1500, size))
            for k in range(size):
                r = row.copy()
                r["created_at"] = t0 + pd.Timedelta(seconds=int(gaps[k]))
                r["amount"] = round(float(row["amount"]) * float(rng.uniform(0.8, 1.2)), 2)
                r["status"], r["pattern"] = "FAILED", "FAILED_BURST"
                extra.append(r)
        df = pd.concat([df, pd.DataFrame(extra)], ignore_index=True)
        df = df.sort_values(["created_at", "customer_id"], kind="mergesort").reset_index(drop=True)
        df["transaction_id"] = [f"TXN{i:08d}" for i in range(1, len(df) + 1)]
        df["merchant_name"] = df["merchant_id"].map(merchants.set_index("merchant_id")["merchant_name"])
        self.truth["anomaly_patterns"] = df.loc[df["pattern"] != "", ["transaction_id", "customer_id", "pattern"]].copy()
        return df

    # ------------------------------------------------------------------ source systems
    def build_sources(self, tx: pd.DataFrame) -> dict[str, pd.DataFrame]:
        rng = self.rng
        iss = self.g["issues"]
        n = len(tx)
        mdr = tx["payment_method"].map(lambda x: METHODS[x][1])
        cost = tx["payment_method"].map(lambda x: METHODS[x][2])

        gw = pd.DataFrame({
            "gateway_ref": [f"GW{hashlib.md5(f'{self.seed}-{t}'.encode()).hexdigest()[:14].upper()}" for t in tx["transaction_id"]],
            "transaction_id": tx["transaction_id"],
            "merchant_id": tx["merchant_id"],
            "amount": tx["amount"],
            "currency": tx["currency"],
            "mdr_fee": np.round(tx["amount"] * mdr, 2),
            "gateway_status": tx["status"],
            "response_code": np.where(tx["status"] == "SUCCESS", "00", _choice(rng, ["05", "51", "54", "91", "96"], n)),
            "gateway_name": tx["payment_method"].map(GATEWAYS),
            "payment_method": tx["payment_method"],
            "card_network": np.where(tx["payment_method"] == "CARD",
                                     _choice(rng, ["VISA", "MASTERCARD", "AMEX", "RUPAY"], n, [0.5, 0.35, 0.08, 0.07]), None),
            "processed_at": tx["created_at"] + pd.to_timedelta(rng.integers(1, 20, n), unit="s"),
        })
        succ = tx.loc[tx["status"] == "SUCCESS"].reset_index(drop=True)
        ns = len(succ)
        ledger = pd.DataFrame({
            "ledger_entry_id": [f"LE{i:09d}" for i in range(1, ns + 1)],
            "transaction_id": succ["transaction_id"],
            "account_id": "ACC-" + succ["merchant_id"],
            "amount": succ["amount"],
            "currency": succ["currency"],
            "entry_type": "MERCHANT_PAYABLE",
            "entry_status": "POSTED",
            "posted_at": succ["created_at"] + pd.to_timedelta(rng.integers(30, 900, ns), unit="s"),
        })
        delay = rng.choice([1, 2], ns, p=[0.72, 0.28])
        bank_name = [BANKS[c][int(rng.integers(0, len(BANKS[c])))] for c in succ["currency"]]
        sdate = succ["created_at"].dt.normalize() + pd.to_timedelta(delay, unit="D")
        bank = pd.DataFrame({
            "settlement_id": [f"ST{i:09d}" for i in range(1, ns + 1)],
            "transaction_id": succ["transaction_id"],
            "bank_name": bank_name,
            "gross_amount": succ["amount"],
            "bank_fee": np.round(succ["amount"] * cost.loc[tx["status"] == "SUCCESS"].to_numpy(), 2),
            "currency": succ["currency"],
            "settlement_date": sdate,
            "settlement_status": "SETTLED",
        })

        # ---------------- reconciliation issue injection (disjoint sets)
        order = ["missing_in_gateway", "missing_in_ledger", "missing_in_bank", "amount_mismatch_ledger",
                 "amount_mismatch_bank", "duplicate_gateway", "delayed_settlement"]
        expected = {"missing_in_gateway": "MISSING_IN_GATEWAY", "missing_in_ledger": "MISSING_IN_LEDGER",
                    "missing_in_bank": "MISSING_IN_BANK", "amount_mismatch_ledger": "AMOUNT_MISMATCH",
                    "amount_mismatch_bank": "AMOUNT_MISMATCH", "duplicate_gateway": "DUPLICATE",
                    "delayed_settlement": "DELAYED_SETTLEMENT"}
        perm = rng.permutation(succ["transaction_id"].to_numpy())
        pos, picked = 0, {}
        for key in order:
            k = _n(float(iss[key]), ns)
            picked[key] = set(perm[pos:pos + k])
            pos += k

        gw = gw.loc[~gw["transaction_id"].isin(picked["missing_in_gateway"])]
        ledger = ledger.loc[~ledger["transaction_id"].isin(picked["missing_in_ledger"])].copy()
        bank = bank.loc[~bank["transaction_id"].isin(picked["missing_in_bank"])].copy()

        def _shift(frame: pd.DataFrame, col: str, ids: set) -> None:
            mask = frame["transaction_id"].isin(ids)
            base = frame.loc[mask, col]
            delta = np.maximum(0.5, base * rng.uniform(0.01, 0.15, mask.sum())) * rng.choice([-1, 1], mask.sum())
            frame.loc[mask, col] = np.round(np.maximum(base + delta, 0.01), 2)

        _shift(ledger, "amount", picked["amount_mismatch_ledger"])
        _shift(bank, "gross_amount", picked["amount_mismatch_bank"])
        dmask = bank["transaction_id"].isin(picked["delayed_settlement"])
        created = tx.set_index("transaction_id")["created_at"]
        bank.loc[dmask, "settlement_date"] = (
            created.loc[bank.loc[dmask, "transaction_id"]].dt.normalize().to_numpy()
            + pd.to_timedelta(rng.integers(4, 16, dmask.sum()), unit="D").to_numpy()
        )
        dups = gw.loc[gw["transaction_id"].isin(picked["duplicate_gateway"])].copy()
        dups["gateway_ref"] = [f"GW{hashlib.md5(f'dup-{self.seed}-{t}'.encode()).hexdigest()[:14].upper()}" for t in dups["transaction_id"]]
        dups["processed_at"] = dups["processed_at"] + pd.to_timedelta(rng.integers(5, 90, len(dups)), unit="s")
        gw = pd.concat([gw, dups], ignore_index=True).sort_values(["processed_at", "gateway_ref"]).reset_index(drop=True)
        bank["net_amount"] = np.round(bank["gross_amount"] - bank["bank_fee"], 2)
        bank["batch_id"] = bank["bank_name"].str.replace(" ", "").str.upper().str[:8] + "-" + bank["settlement_date"].dt.strftime("%Y%m%d")

        truth = pd.DataFrame({"transaction_id": succ["transaction_id"], "expected_status": "MATCHED", "injected_issue": ""})
        for key, ids in picked.items():
            m = truth["transaction_id"].isin(ids)
            truth.loc[m, "expected_status"] = expected[key]
            truth.loc[m, "injected_issue"] = key
        self.truth["reconciliation"] = truth

        # ---------------- refunds & disputes
        refunds = self._refunds(tx, succ)
        disputes = self._disputes(succ, picked["duplicate_gateway"])
        return {"gateway_records": gw, "ledger_records": ledger, "bank_settlements": bank,
                "refunds": refunds, "disputes": disputes}

    def _refunds(self, tx: pd.DataFrame, succ: pd.DataFrame) -> pd.DataFrame:
        rng = self.rng
        base = succ.sample(frac=float(self.g["refund_rate"]), random_state=self.seed)
        counts = succ.groupby("customer_id").size()
        eligible = counts[counts >= 4].index.to_numpy()
        abnormal = rng.choice(eligible, int(self.g["patterns"]["abnormal_refund_customers"]), replace=False)
        ab_tx = succ.loc[succ["customer_id"].isin(abnormal)]
        ab_tx = ab_tx.loc[rng.random(len(ab_tx)) < 0.85]
        self.truth["abnormal_refund_customers"] = pd.DataFrame({"customer_id": sorted(abnormal)})
        r = pd.concat([base, ab_tx]).drop_duplicates("transaction_id").sort_values("created_at").reset_index(drop=True)
        n = len(r)
        full = rng.random(n) < 0.6
        amount = np.where(full, r["amount"], np.round(r["amount"] * rng.uniform(0.1, 0.9, n), 2))
        status = _choice(rng, ["PROCESSED", "PENDING", "REJECTED"], n, [0.85, 0.10, 0.05])
        req = r["created_at"] + pd.to_timedelta(rng.integers(3600, 25 * 86400, n), unit="s")
        proc = req + pd.to_timedelta(rng.integers(1, 5, n), unit="D")
        return pd.DataFrame({
            "refund_id": [f"RF{i:08d}" for i in range(1, n + 1)],
            "transaction_id": r["transaction_id"], "customer_id": r["customer_id"],
            "refund_amount": amount, "currency": r["currency"],
            "reason": _choice(rng, REFUND_REASONS, n, [0.35, 0.2, 0.25, 0.05, 0.15]),
            "refund_status": status, "requested_at": req,
            "processed_at": pd.Series(proc).where(status == "PROCESSED"),
        })

    def _disputes(self, succ: pd.DataFrame, dup_ids: set) -> pd.DataFrame:
        rng = self.rng
        base = succ.sample(frac=float(self.g["dispute_rate"]), random_state=self.seed + 1)
        dup = succ.loc[succ["transaction_id"].isin(dup_ids)]
        dup = dup.loc[rng.random(len(dup)) < 0.5]
        d = pd.concat([base.assign(_dup=False), dup.assign(_dup=True)]).drop_duplicates("transaction_id")
        d = d.sort_values("created_at").reset_index(drop=True)
        n = len(d)
        reason = np.where(d["_dup"], "DUPLICATE_CHARGE", _choice(rng, DISPUTE_REASONS, n, [0.3, 0.3, 0.25, 0.15]))
        status = _choice(rng, ["OPEN", "UNDER_REVIEW", "WON", "LOST"], n, [0.3, 0.15, 0.3, 0.25])
        opened = d["created_at"] + pd.to_timedelta(rng.integers(2, 40, n), unit="D")
        resolved = opened + pd.to_timedelta(rng.integers(5, 45, n), unit="D")
        return pd.DataFrame({
            "dispute_id": [f"DP{i:07d}" for i in range(1, n + 1)],
            "transaction_id": d["transaction_id"], "customer_id": d["customer_id"],
            "disputed_amount": d["amount"], "currency": d["currency"], "reason": reason,
            "dispute_status": status, "opened_at": opened,
            "resolved_at": pd.Series(resolved).where(np.isin(status, ["WON", "LOST"])),
        })

    # ------------------------------------------------------------------ raw-ification
    def _messy(self, frames: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
        rng = self.rng
        iss = self.g["issues"]
        out = {}
        tx = frames["transactions"].copy()
        n = len(tx)
        raw_status = tx["status"].copy()
        for canon, (variants, w) in STATUS_VARIANTS.items():
            m = (tx["status"] == canon).to_numpy()
            raw_status[m] = _choice(rng, variants, int(m.sum()), w)
        inv = rng.choice(n, _n(float(iss["invalid_status"]), n), replace=False)
        raw_status.iloc[inv] = _choice(rng, INVALID_STATUSES, len(inv))
        self.truth["invalid_status"] = tx.iloc[inv][["transaction_id", "status"]].rename(columns={"status": "true_status"})
        nul = rng.choice(n, _n(float(iss["null_amount"]), n), replace=False)
        amount = tx["amount"].map(lambda v: f"{v:.2f}")
        amount.iloc[nul] = ""
        self.truth["null_amount"] = tx.iloc[nul][["transaction_id"]]
        out["transactions"] = pd.DataFrame({
            "transaction_id": tx["transaction_id"], "customer_id": tx["customer_id"],
            "merchant_id": tx["merchant_id"], "merchant_category": tx["merchant_category"],
            "amount": amount, "currency": tx["currency"], "payment_method": tx["payment_method"],
            "channel": tx["channel"], "status": raw_status,
            "created_at": _iso(tx["created_at"], "%Y-%m-%dT%H:%M:%S"),
        })
        cust = frames["customers"].copy()
        gw = frames["gateway_records"].copy()
        gw["gateway_status"] = np.where(rng.random(len(gw)) < 0.05, gw["gateway_status"].str.lower(), gw["gateway_status"])
        gw["processed_at"] = _iso(gw["processed_at"], "%Y-%m-%dT%H:%M:%SZ")
        led = frames["ledger_records"].copy()
        led["amount"] = led["amount"].map(lambda v: f"{v:.2f}")
        led["currency"] = np.where(rng.random(len(led)) < 0.03, led["currency"].str.lower(), led["currency"])
        led["posted_at"] = _iso(led["posted_at"], "%Y-%m-%d %H:%M:%S")
        bank = frames["bank_settlements"].copy()
        bank["settlement_date"] = _iso(bank["settlement_date"], "%Y-%m-%d")
        ref = frames["refunds"].copy()
        for c in ("requested_at", "processed_at"):
            ref[c] = _iso(ref[c], "%Y-%m-%d %H:%M:%S")
        dis = frames["disputes"].copy()
        for c in ("opened_at", "resolved_at"):
            dis[c] = _iso(dis[c], "%Y-%m-%d")

        # null optional attributes
        rate = float(iss["null_attribute"])
        for frame, cols in ((cust, ["email", "phone", "city"]), (out["transactions"], ["merchant_category", "channel"])):
            for col in cols:
                mask = rng.random(len(frame)) < rate
                frame[col] = frame[col].astype(object).where(~mask, None)

        out.update({"customers": cust, "merchants": frames["merchants"], "gateway_records": gw,
                    "ledger_records": led, "bank_settlements": bank, "refunds": ref, "disputes": dis})
        # replayed rows (exact duplicates) from upstream ingestion retries
        replay = {}
        for name in ("transactions", "gateway_records", "ledger_records", "bank_settlements"):
            f = out[name]
            k = _n(float(iss["exact_duplicate_rows"]), len(f))
            idx = rng.choice(len(f), k, replace=False)
            replay[name] = k
            out[name] = pd.concat([f, f.iloc[idx]], ignore_index=True)
        self.truth["exact_duplicates"] = pd.DataFrame({"table": list(replay), "replayed_rows": list(replay.values())})
        return out

    # ------------------------------------------------------------------ public API
    def generate(self) -> dict[str, pd.DataFrame]:
        log.info("Generating synthetic data (seed=%s, transactions=%s)", self.seed, self.g["n_transactions"])
        customers = self.customers()
        merchants = self.merchants()
        tx = self.transactions(customers, merchants)
        sources = self.build_sources(tx)
        frames = {"customers": customers, "merchants": merchants, "transactions": tx, **sources}
        return self._messy(frames)

    def write(self, out_dir: Path) -> dict[str, Any]:
        raw = self.generate()
        out_dir.mkdir(parents=True, exist_ok=True)
        gt = out_dir / "_ground_truth"
        gt.mkdir(exist_ok=True)
        hashes = {}
        for name, fname in RAW_FILES.items():
            path = out_dir / fname
            df = raw[name]
            if fname.endswith(".jsonl"):
                df.to_json(path, orient="records", lines=True, date_format="iso")
            elif fname.endswith(".json"):
                path.write_text(json.dumps(json.loads(df.to_json(orient="records")), indent=1))
            else:
                df.to_csv(path, index=False)
            hashes[fname] = hashlib.sha256(path.read_bytes()).hexdigest()
        for name, df in self.truth.items():
            df.to_csv(gt / f"{name}.csv", index=False)
        manifest = {
            "seed": self.seed, "start_date": str(self.start.date()), "as_of_date": str(self.as_of.date()),
            "row_counts": {k: int(len(v)) for k, v in raw.items()}, "sha256": hashes,
        }
        (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
        log.info("Raw files written to %s: %s", out_dir, manifest["row_counts"])
        return manifest


def generate_raw_data(cfg: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    return SyntheticDataGenerator(cfg).write(out_dir)
