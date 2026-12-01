"""Deterministic three-way reconciliation engine.

Compares Payment Gateway ↔ Internal Ledger ↔ Bank Settlement on a configurable
match key, applies configurable tolerances and SLA rules, and assigns exactly
one status per transaction using a configurable priority order. Every result
carries a human-readable explanation so operations teams can act on it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from fintech_platform.logging_utils import get_logger

log = get_logger("reconciliation")

STATUSES = ["MATCHED", "AMOUNT_MISMATCH", "MISSING_IN_GATEWAY", "MISSING_IN_LEDGER",
            "MISSING_IN_BANK", "DUPLICATE", "DELAYED_SETTLEMENT"]
PAIRS = {  # pair name: (left source, right source)
    "gateway_vs_ledger": ("gateway", "ledger"),
    "ledger_vs_bank": ("ledger", "bank"),
    "gateway_vs_bank": ("gateway", "bank"),
}
ACTIONS = {
    "MISSING_IN_GATEWAY": ("Payments Ops", "Request gateway transaction report for the ID; confirm whether the charge was captured outside the gateway."),
    "MISSING_IN_LEDGER": ("Finance / GL", "Post the missing ledger entry after validating the gateway capture and bank credit."),
    "MISSING_IN_BANK": ("Treasury", "Raise a settlement enquiry with the acquiring bank; funds are captured but not received."),
    "AMOUNT_MISMATCH": ("Finance / GL", "Compare source documents, correct the erroneous system and book an adjustment entry."),
    "DUPLICATE": ("Payments Ops", "Verify double capture with the gateway; refund the duplicate charge if confirmed."),
    "DELAYED_SETTLEMENT": ("Treasury", "Track against bank SLA; escalate if repeated for the same bank/batch."),
    "MATCHED": ("—", "No action required."),
}


@dataclass
class MatchingRules:
    match_key: str = "transaction_id"
    amount_tolerance_abs: float = 0.01
    amount_tolerance_pct: float = 0.0
    require_currency_match: bool = True
    settlement_sla_days: int = 2
    priority: list[str] = field(default_factory=lambda: ["DUPLICATE", "MISSING_IN_GATEWAY", "MISSING_IN_LEDGER",
                                                         "MISSING_IN_BANK", "AMOUNT_MISMATCH",
                                                         "DELAYED_SETTLEMENT", "MATCHED"])
    high_severity_usd: float = 500.0
    rule_version: str = "1.0.0"

    @classmethod
    def from_config(cls, cfg: dict[str, Any]) -> "MatchingRules":
        r = cfg["reconciliation"]
        rules = cls(match_key=r["match_key"], amount_tolerance_abs=float(r["amount_tolerance_abs"]),
                    amount_tolerance_pct=float(r["amount_tolerance_pct"]),
                    require_currency_match=bool(r["require_currency_match"]),
                    settlement_sla_days=int(r["settlement_sla_days"]), priority=list(r["priority"]),
                    high_severity_usd=float(r["high_severity_usd"]),
                    rule_version=str(cfg["project"]["rule_version"]))
        rules.validate()
        return rules

    def validate(self) -> None:
        unknown = set(self.priority) - set(STATUSES)
        if unknown:
            raise ValueError(f"Unknown statuses in reconciliation priority: {unknown}")
        if self.priority[-1] != "MATCHED":
            raise ValueError("MATCHED must be the last (fallback) entry in the priority list")
        if self.amount_tolerance_abs < 0 or self.amount_tolerance_pct < 0:
            raise ValueError("Tolerances must be non-negative")

    def tolerance(self, reference: pd.Series) -> pd.Series:
        return np.maximum(self.amount_tolerance_abs, reference.abs() * self.amount_tolerance_pct)


def _aggregate(df: pd.DataFrame, key: str, amount_col: str, prefix: str, extra: dict[str, str]) -> pd.DataFrame:
    agg = {f"{prefix}_count": (key, "size"), f"{prefix}_amount": (amount_col, "first"),
           f"{prefix}_currency": ("currency", "first")}
    for out_col, src in extra.items():
        agg[out_col] = (src, "first")
    return df.groupby(key, sort=True).agg(**agg).reset_index()


def _compare(left_amt, right_amt, left_cur, right_cur, left_cnt, right_cnt, rules: MatchingRules):
    """Return (outcome, difference) for one pair of sources."""
    l_has, r_has = left_cnt > 0, right_cnt > 0
    diff = (left_amt - right_amt).round(2)
    tol = rules.tolerance(left_amt.fillna(right_amt))
    cur_bad = (left_cur != right_cur) if rules.require_currency_match else pd.Series(False, index=left_amt.index)
    outcome = np.select(
        [~l_has & ~r_has, ~l_has, ~r_has, cur_bad, diff.abs() > tol],
        ["BOTH_MISSING", "LEFT_MISSING", "RIGHT_MISSING", "CURRENCY_MISMATCH", "AMOUNT_DIFF"],
        default="MATCH",
    )
    return pd.Series(outcome, index=left_amt.index), diff.where(l_has & r_has)


class ReconciliationEngine:
    def __init__(self, rules: MatchingRules):
        self.rules = rules

    def run(self, transactions: pd.DataFrame, gateway: pd.DataFrame, ledger: pd.DataFrame,
            bank: pd.DataFrame, fx: dict[str, float], run_id: str = "manual") -> pd.DataFrame:
        r, key = self.rules, self.rules.match_key
        gw_ok = gateway.loc[gateway["gateway_status"] == "SUCCESS"]
        g = _aggregate(gw_ok.sort_values(["processed_at", "gateway_ref"]), key, "amount", "gateway",
                       {"gateway_ref": "gateway_ref", "gateway_processed_at": "processed_at", "mdr_fee": "mdr_fee"})
        led = _aggregate(ledger.sort_values(["posted_at", "ledger_entry_id"]), key, "amount", "ledger",
                         {"ledger_entry_id": "ledger_entry_id", "ledger_posted_at": "posted_at"})
        b = _aggregate(bank.sort_values(["settlement_date", "settlement_id"]), key, "gross_amount", "bank",
                       {"settlement_id": "settlement_id", "settlement_date": "settlement_date",
                        "bank_name": "bank_name", "batch_id": "batch_id", "bank_fee": "bank_fee"})
        core = transactions[[key, "customer_id", "merchant_id", "payment_method", "created_at", "created_date",
                             "currency", "amount", "status_resolved"]].rename(
            columns={"currency": "core_currency", "amount": "core_amount", "status_resolved": "core_status"})

        universe = pd.Index(core.loc[core["core_status"] == "SUCCESS", key]).union(g[key]).union(led[key]).union(b[key])
        df = pd.DataFrame({key: universe.sort_values()})
        df = df.merge(core, on=key, how="left").merge(g, on=key, how="left").merge(led, on=key, how="left").merge(b, on=key, how="left")
        for p in ("gateway", "ledger", "bank"):
            df[f"{p}_count"] = df[f"{p}_count"].fillna(0).astype(int)

        for pair, (lft, rgt) in PAIRS.items():
            df[pair], df[f"{pair}_diff"] = _compare(df[f"{lft}_amount"], df[f"{rgt}_amount"], df[f"{lft}_currency"],
                                                    df[f"{rgt}_currency"], df[f"{lft}_count"], df[f"{rgt}_count"], r)

        df["currency"] = df["core_currency"].fillna(df["gateway_currency"]).fillna(df["ledger_currency"]).fillna(df["bank_currency"])
        df["reference_amount"] = df["gateway_amount"].fillna(df["ledger_amount"]).fillna(df["bank_amount"]).fillna(df["core_amount"])
        created_day = df["created_date"].fillna(pd.to_datetime(df["gateway_processed_at"]).dt.normalize())
        df["settlement_delay_days"] = (pd.to_datetime(df["settlement_date"]) - created_day).dt.days

        amount_bad = df[list(PAIRS)].isin(["AMOUNT_DIFF", "CURRENCY_MISMATCH"]).any(axis=1)
        conditions = {
            "DUPLICATE": (df[["gateway_count", "ledger_count", "bank_count"]] > 1).any(axis=1),
            "MISSING_IN_GATEWAY": df["gateway_count"] == 0,
            "MISSING_IN_LEDGER": df["ledger_count"] == 0,
            "MISSING_IN_BANK": df["bank_count"] == 0,
            "AMOUNT_MISMATCH": amount_bad,
            "DELAYED_SETTLEMENT": df["settlement_delay_days"] > r.settlement_sla_days,
            "MATCHED": pd.Series(True, index=df.index),
        }
        gl, lb, gb = (df[p].isin(["AMOUNT_DIFF", "CURRENCY_MISMATCH"]) for p in PAIRS)
        df["mismatch_source"] = np.select(
            [~amount_bad, gl & lb & ~gb, lb & gb & ~gl, gl & gb & ~lb],
            ["", "LEDGER", "BANK", "GATEWAY"], default="MULTIPLE")
        df["recon_status"] = np.select([conditions[s] for s in r.priority], r.priority, default="MATCHED")
        df["secondary_flags"] = self._secondary(df, conditions)
        diffs = df[[f"{p}_diff" for p in PAIRS]].abs()
        df["max_amount_diff"] = diffs.max(axis=1).fillna(0.0)
        df["usd_rate"] = df["currency"].map(fx).fillna(1.0)
        df["reference_amount_usd"] = (df["reference_amount"] * df["usd_rate"]).round(2)
        df["amount_at_risk_usd"] = self._at_risk(df).round(2)
        df["severity"] = self._severity(df)
        df["explanation"] = self._explain(df)
        df["owner_team"] = df["recon_status"].map(lambda s: ACTIONS[s][0])
        df["recommended_action"] = df["recon_status"].map(lambda s: ACTIONS[s][1])
        df["rule_version"] = r.rule_version
        df["run_id"] = run_id
        cols = [key, "recon_status", "severity", "explanation", "secondary_flags", "owner_team", "recommended_action",
                "customer_id", "merchant_id", "payment_method", "created_at", "created_date", "currency", "usd_rate",
                "core_status", "core_amount", "gateway_count", "gateway_ref", "gateway_amount", "mdr_fee",
                "gateway_processed_at", "ledger_count", "ledger_entry_id", "ledger_amount", "ledger_posted_at",
                "bank_count", "settlement_id", "bank_amount", "bank_fee", "bank_name", "batch_id", "settlement_date",
                "settlement_delay_days", *PAIRS, "mismatch_source", *[f"{p}_diff" for p in PAIRS], "max_amount_diff",
                "reference_amount", "reference_amount_usd", "amount_at_risk_usd", "rule_version", "run_id"]
        out = df[cols].reset_index(drop=True)
        log.info("Reconciled %d transactions: %s", len(out), out["recon_status"].value_counts().to_dict())
        return out

    # ------------------------------------------------------------------ helpers
    def _secondary(self, df: pd.DataFrame, conditions: dict[str, pd.Series]) -> pd.Series:
        names = [s for s in self.rules.priority if s != "MATCHED"]
        mat = pd.DataFrame({s: conditions[s] for s in names})
        flags = mat.apply(lambda row: ",".join([n for n in names if row[n]]), axis=1)
        primary = df["recon_status"]
        return pd.Series([",".join(f for f in fl.split(",") if f and f != p) for fl, p in zip(flags, primary)],
                         index=df.index)

    @staticmethod
    def _at_risk(df: pd.DataFrame) -> pd.Series:
        s = df["recon_status"]
        risk = pd.Series(0.0, index=df.index)
        full = s.isin(["MISSING_IN_GATEWAY", "MISSING_IN_LEDGER", "MISSING_IN_BANK", "DELAYED_SETTLEMENT"])
        risk[full] = df.loc[full, "reference_amount_usd"]
        dup = s == "DUPLICATE"
        risk[dup] = df.loc[dup, "reference_amount_usd"]  # one extra capture of the same amount
        mm = s == "AMOUNT_MISMATCH"
        risk[mm] = df.loc[mm, "max_amount_diff"] * df.loc[mm, "usd_rate"]
        return risk.fillna(0.0)

    def _severity(self, df: pd.DataFrame) -> pd.Series:
        s, risk = df["recon_status"], df["amount_at_risk_usd"]
        high = (s.isin(["MISSING_IN_BANK", "DUPLICATE", "MISSING_IN_LEDGER"]) | (risk >= self.rules.high_severity_usd)) & (s != "MATCHED")
        medium = s.isin(["AMOUNT_MISMATCH", "MISSING_IN_GATEWAY"]) | (df["settlement_delay_days"] > self.rules.settlement_sla_days + 5)
        return pd.Series(np.select([s == "MATCHED", high, medium], ["NONE", "HIGH", "MEDIUM"], default="LOW"), index=df.index)

    def _explain(self, df: pd.DataFrame) -> pd.Series:
        sla = self.rules.settlement_sla_days

        def fmt(v):
            return "n/a" if pd.isna(v) else f"{v:,.2f}"

        out = []
        for row in df.itertuples(index=False):
            s, cur = row.recon_status, row.currency
            if s == "MATCHED":
                txt = (f"All three sources agree: {cur} {fmt(row.gateway_amount)} captured, posted and settled "
                       f"in {int(row.settlement_delay_days)} day(s) (SLA {sla}).")
            elif s == "DUPLICATE":
                txt = (f"Duplicate records detected: gateway={row.gateway_count}, ledger={row.ledger_count}, "
                       f"bank={row.bank_count} entries for one transaction. Customer may have been charged more than once.")
            elif s == "MISSING_IN_GATEWAY":
                txt = (f"No successful gateway record, but ledger shows {cur} {fmt(row.ledger_amount)} and bank "
                       f"{'settled ' + cur + ' ' + fmt(row.bank_amount) if row.bank_count else 'has no settlement'}.")
            elif s == "MISSING_IN_LEDGER":
                txt = (f"Gateway captured {cur} {fmt(row.gateway_amount)} but no ledger entry exists"
                       f"{' although the bank settled ' + cur + ' ' + fmt(row.bank_amount) if row.bank_count else ''}.")
            elif s == "MISSING_IN_BANK":
                txt = (f"Captured ({cur} {fmt(row.gateway_amount)}) and posted to ledger but no bank settlement "
                       f"received; outstanding settlement.")
            elif s == "AMOUNT_MISMATCH":
                parts = [f"{p.replace('_vs_', ' vs ')} differs by {fmt(getattr(row, p + '_diff'))}"
                         for p in PAIRS if getattr(row, p) in ("AMOUNT_DIFF", "CURRENCY_MISMATCH")]
                src = f" Odd one out: {row.mismatch_source}." if row.mismatch_source not in ("", "MULTIPLE") else ""
                txt = (f"Amounts disagree beyond tolerance ({cur}): gateway {fmt(row.gateway_amount)}, ledger "
                       f"{fmt(row.ledger_amount)}, bank {fmt(row.bank_amount)}; " + "; ".join(parts) + "." + src)
            else:
                txt = (f"Settled {int(row.settlement_delay_days)} days after capture by {row.bank_name} "
                       f"(SLA {sla} days); amounts agree.")
            if row.secondary_flags:
                txt += f" Also flagged: {row.secondary_flags}."
            out.append(txt)
        return pd.Series(out, index=df.index)


def summarise(results: pd.DataFrame) -> pd.DataFrame:
    g = results.groupby("recon_status").agg(transactions=("transaction_id", "size"),
                                            reference_value_usd=("reference_amount_usd", "sum"),
                                            amount_at_risk_usd=("amount_at_risk_usd", "sum")).reset_index()
    g["share"] = g["transactions"] / g["transactions"].sum()
    return g.sort_values("transactions", ascending=False).reset_index(drop=True)
