"""Explainable anomaly detection (statistics + business rules, no black boxes).

Every flag records the method, observed value, threshold and a plain-language
explanation. Flags mean "requires review", never "confirmed fraud".
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from fintech_platform.logging_utils import get_logger

log = get_logger("anomaly")
REVIEW_NOTE = "Statistical signal only - requires analyst review; not a confirmed fraud finding."
COLUMNS = ["anomaly_id", "anomaly_type", "method", "transaction_id", "customer_id", "event_time", "observed_value",
           "threshold", "score", "risk_score", "severity", "explanation", "review_status"]


def modified_zscore(values: pd.Series) -> pd.Series:
    """Iglewicz-Hoaglin modified z-score (robust to outliers): 0.6745*(x-median)/MAD."""
    med = values.median()
    mad = (values - med).abs().median()
    if mad == 0 or np.isnan(mad):
        return pd.Series(0.0, index=values.index)
    return 0.6745 * (values - med) / mad


def iqr_bounds(values: pd.Series, k: float) -> tuple[float, float]:
    q1, q3 = values.quantile(0.25), values.quantile(0.75)
    iqr = q3 - q1
    return q1 - k * iqr, q3 + k * iqr


def _severity(risk: pd.Series) -> pd.Series:
    return pd.Series(np.select([risk >= 80, risk >= 60], ["HIGH", "MEDIUM"], default="LOW"), index=risk.index)


def _risk(score: pd.Series, threshold: float) -> pd.Series:
    """Map score to 0-100: threshold -> 50, 2x threshold -> 100 (capped)."""
    return (50 * score / threshold).clip(0, 100).round(1)


class AnomalyDetector:
    def __init__(self, cfg: dict[str, Any]):
        self.a = cfg["anomaly"]
        self.sla = int(cfg["reconciliation"]["settlement_sla_days"])

    # 1 ---------------------------------------------------------------- high value
    def high_value(self, tx: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
        thr, k = float(self.a["high_value_modified_z"]), float(self.a["iqr_multiplier"])
        df = tx.loc[tx["status_resolved"] == "SUCCESS", ["transaction_id", "customer_id", "created_at", "amount_usd",
                                                           "merchant_category"]].dropna(subset=["amount_usd"])
        df = df.merge(customers[["customer_id", "segment"]], on="customer_id", how="left")
        df["log_amt"] = np.log1p(df["amount_usd"])
        # Peer group = segment x category; sparse groups fall back to the whole segment
        min_peers = 30
        df["peer"] = df["segment"].fillna("UNKNOWN") + "/" + df["merchant_category"].fillna("UNKNOWN")
        small = df.groupby("peer")["peer"].transform("size") < min_peers
        df.loc[small, "peer"] = df.loc[small, "segment"].fillna("UNKNOWN") + "/ALL CATEGORIES"
        parts = []
        for peer, grp in df.groupby("peer"):
            if len(grp) < min_peers:
                continue
            z = modified_zscore(grp["log_amt"])
            _, hi = iqr_bounds(grp["log_amt"], k)
            flag = grp.loc[(z > thr) & (grp["log_amt"] > hi)].copy()
            if flag.empty:
                continue
            flag["score"] = z[flag.index]
            flag["threshold"] = thr
            flag["peer_median"] = np.expm1(grp["log_amt"].median())
            parts.append(flag)
        if not parts:
            return pd.DataFrame(columns=COLUMNS)
        f = pd.concat(parts)
        return pd.DataFrame({
            "anomaly_type": "UNUSUALLY_HIGH_TRANSACTION", "method": "Modified Z-score + IQR fence (log amount, peer group)",
            "transaction_id": f["transaction_id"], "customer_id": f["customer_id"], "event_time": f["created_at"],
            "observed_value": f["amount_usd"].round(2), "threshold": thr, "score": f["score"].round(2),
            "explanation": [f"USD {a:,.2f} vs peer median USD {m:,.2f} for {p}; modified z={z:.1f} (> {thr})."
                            for a, m, p, z in zip(f["amount_usd"], f["peer_median"], f["peer"], f["score"])],
        })

    # 2 ---------------------------------------------------------------- repeated
    def repeated(self, tx: pd.DataFrame) -> pd.DataFrame:
        win = pd.Timedelta(minutes=int(self.a["repeated_window_minutes"]))
        min_n = int(self.a["repeated_min_count"])
        df = tx.loc[tx["status_resolved"] == "SUCCESS"].dropna(subset=["amount"])
        df = df.sort_values(["customer_id", "merchant_id", "amount", "created_at"])
        key = ["customer_id", "merchant_id", "amount"]
        df = df.loc[df.duplicated(key, keep=False)].copy()
        if df.empty:
            return pd.DataFrame(columns=COLUMNS)
        gap = df.groupby(key)["created_at"].diff()
        df["cluster"] = (gap.isna() | (gap > win)).cumsum()
        size = df.groupby("cluster")["transaction_id"].transform("size")
        span = df.groupby("cluster")["created_at"].transform(lambda s: (s.max() - s.min()).total_seconds() / 60)
        f = df.loc[size >= min_n].assign(cluster_size=size, span_min=span)
        return pd.DataFrame({
            "anomaly_type": "REPEATED_TRANSACTION", "method": f"Business rule: >= {min_n} identical txns within {win.seconds // 60} min",
            "transaction_id": f["transaction_id"], "customer_id": f["customer_id"], "event_time": f["created_at"],
            "observed_value": f["cluster_size"].astype(float), "threshold": float(min_n),
            "score": f["cluster_size"].astype(float),
            "explanation": [f"{n} identical {c} {a:,.2f} payments to {m} within {s:.0f} min."
                            for n, c, a, m, s in zip(f["cluster_size"], f["currency"], f["amount"], f["merchant_id"], f["span_min"])],
        })

    # 3 ---------------------------------------------------------------- failed bursts
    def failed_payments(self, tx: pd.DataFrame) -> pd.DataFrame:
        hours, min_n = int(self.a["failed_window_hours"]), int(self.a["failed_min_count"])
        df = tx.loc[tx["status_resolved"] == "FAILED", ["transaction_id", "customer_id", "created_at"]].sort_values(["customer_id", "created_at"])
        if df.empty:
            return pd.DataFrame(columns=COLUMNS)
        df = df.set_index("created_at")
        df["rolling"] = df.groupby("customer_id")["transaction_id"].transform(lambda s: s.rolling(f"{hours}h").count())
        df = df.reset_index()
        hit = df.loc[df["rolling"] >= min_n]
        peak = hit.sort_values(["customer_id", "rolling", "created_at"]).groupby("customer_id").tail(1)
        return pd.DataFrame({
            "anomaly_type": "MULTIPLE_FAILED_PAYMENTS", "method": f"Rolling {hours}h count of failed attempts per customer",
            "transaction_id": peak["transaction_id"], "customer_id": peak["customer_id"], "event_time": peak["created_at"],
            "observed_value": peak["rolling"].astype(float), "threshold": float(min_n), "score": peak["rolling"].astype(float),
            "explanation": [f"{int(n)} failed payment attempts within {hours}h (rule >= {min_n}); possible card testing or integration issue."
                            for n in peak["rolling"]],
        })

    # 4 ---------------------------------------------------------------- refunds
    def refund_pattern(self, tx: pd.DataFrame, refunds: pd.DataFrame) -> pd.DataFrame:
        min_n, thr = int(self.a["refund_min_count"]), float(self.a["refund_ratio_threshold"])
        succ = tx.loc[tx["status_resolved"] == "SUCCESS"].groupby("customer_id").size().rename("successful")
        ref = refunds.groupby("customer_id").agg(refunds=("refund_id", "size"), last=("requested_at", "max"))
        df = ref.join(succ, how="left").fillna({"successful": 0})
        df["ratio"] = df["refunds"] / df["successful"].replace(0, np.nan)
        pop_ratio = df["ratio"].median()
        f = df.loc[(df["refunds"] >= min_n) & (df["ratio"] >= thr)].reset_index()
        return pd.DataFrame({
            "anomaly_type": "ABNORMAL_REFUND_PATTERN", "method": f"Business rule: refund ratio >= {thr:.0%} with >= {min_n} refunds",
            "transaction_id": None, "customer_id": f["customer_id"], "event_time": f["last"],
            "observed_value": f["ratio"].round(3), "threshold": thr, "score": f["ratio"].round(3),
            "explanation": [f"{int(r)} refunds on {int(s)} successful payments ({x:.0%}); typical refunding customer ratio {pop_ratio:.0%}."
                            for r, s, x in zip(f["refunds"], f["successful"], f["ratio"])],
        })

    # 5 ---------------------------------------------------------------- settlement delay
    def settlement_delay(self, recon: pd.DataFrame) -> pd.DataFrame:
        thr = float(self.a["settlement_delay_z"])
        df = recon.dropna(subset=["settlement_delay_days"]).copy()
        stats = df.groupby("bank_name")["settlement_delay_days"].agg(["mean", "std"])
        df = df.join(stats, on="bank_name")
        df["z"] = (df["settlement_delay_days"] - df["mean"]) / df["std"].replace(0, np.nan)
        f = df.loc[(df["z"] > thr) & (df["settlement_delay_days"] > self.sla)]
        return pd.DataFrame({
            "anomaly_type": "UNEXPECTED_SETTLEMENT_DELAY", "method": "Z-score of settlement delay per bank",
            "transaction_id": f["transaction_id"], "customer_id": f["customer_id"], "event_time": f["settlement_date"],
            "observed_value": f["settlement_delay_days"].astype(float), "threshold": thr, "score": f["z"].round(2),
            "explanation": [f"{b} settled after {int(d)} days vs bank mean {m:.1f}d (z={z:.1f} > {thr})."
                            for b, d, m, z in zip(f["bank_name"], f["settlement_delay_days"], f["mean"], f["z"])],
        })

    def run(self, tx: pd.DataFrame, customers: pd.DataFrame, refunds: pd.DataFrame, recon: pd.DataFrame) -> pd.DataFrame:
        frames = [
            (self.high_value(tx, customers), float(self.a["high_value_modified_z"])),
            (self.repeated(tx), float(self.a["repeated_min_count"])),
            (self.failed_payments(tx), float(self.a["failed_min_count"])),
            (self.refund_pattern(tx, refunds), float(self.a["refund_ratio_threshold"])),
            (self.settlement_delay(recon), float(self.a["settlement_delay_z"])),
        ]
        parts = []
        for frame, thr in frames:
            if frame.empty:
                continue
            frame = frame.copy()
            frame["risk_score"] = _risk(frame["score"].astype(float), thr)
            parts.append(frame)
        if not parts:
            return pd.DataFrame(columns=COLUMNS)
        out = pd.concat(parts, ignore_index=True)
        out["severity"] = _severity(out["risk_score"])
        out["review_status"] = "REQUIRES_REVIEW"
        out["explanation"] = out["explanation"] + " " + REVIEW_NOTE
        out["event_time"] = pd.to_datetime(out["event_time"])
        out = out.sort_values(["anomaly_type", "event_time", "customer_id"], kind="mergesort").reset_index(drop=True)
        out["anomaly_id"] = [f"AN{i:06d}" for i in range(1, len(out) + 1)]
        log.info("Anomalies flagged: %s", out["anomaly_type"].value_counts().to_dict())
        return out[COLUMNS]
