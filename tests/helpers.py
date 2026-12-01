"""Hand-built source records for deterministic known-answer tests."""
from __future__ import annotations

import pandas as pd

T0 = pd.Timestamp("2026-03-02 10:00:00")
FX = {"USD": 1.0, "EUR": 1.08}


def build(cases: list[dict]):
    """Each case: id, amount, and optional overrides:
    core_status, gw (list of amounts | None), gw_status, ledger (amount | None),
    bank (amount | None), bank_currency, delay_days."""
    tx, gw, led, bank = [], [], [], []
    for c in cases:
        tid, amt = c["id"], c["amount"]
        tx.append({"transaction_id": tid, "customer_id": "C1", "merchant_id": "M1", "payment_method": "CARD",
                   "created_at": T0, "created_date": T0.normalize(), "currency": "USD", "amount": amt,
                   "status_resolved": c.get("core_status", "SUCCESS")})
        gws = c.get("gw", [amt])
        for i, ga in enumerate(gws or []):
            gw.append({"gateway_ref": f"G-{tid}-{i}", "transaction_id": tid, "amount": ga, "currency": "USD",
                       "mdr_fee": round(ga * 0.02, 2), "gateway_status": c.get("gw_status", "SUCCESS"),
                       "processed_at": T0 + pd.Timedelta(seconds=5 + i)})
        la = c.get("ledger", amt)
        if la is not None:
            led.append({"ledger_entry_id": f"L-{tid}", "transaction_id": tid, "amount": la, "currency": "USD",
                        "posted_at": T0 + pd.Timedelta(minutes=5)})
        ba = c.get("bank", amt)
        if ba is not None:
            bank.append({"settlement_id": f"S-{tid}", "transaction_id": tid, "gross_amount": ba,
                         "bank_fee": round(ba * 0.01, 2), "currency": c.get("bank_currency", "USD"),
                         "settlement_date": T0.normalize() + pd.Timedelta(days=c.get("delay_days", 1)),
                         "bank_name": "Test Bank", "batch_id": "B1"})
    cols_g = ["gateway_ref", "transaction_id", "amount", "currency", "mdr_fee", "gateway_status", "processed_at"]
    cols_l = ["ledger_entry_id", "transaction_id", "amount", "currency", "posted_at"]
    cols_b = ["settlement_id", "transaction_id", "gross_amount", "bank_fee", "currency", "settlement_date", "bank_name", "batch_id"]
    return (pd.DataFrame(tx), pd.DataFrame(gw, columns=cols_g), pd.DataFrame(led, columns=cols_l),
            pd.DataFrame(bank, columns=cols_b))


KNOWN_CASES = [
    ({"id": "T01", "amount": 100.00}, "MATCHED"),
    ({"id": "T02", "amount": 100.00, "ledger": 100.50}, "AMOUNT_MISMATCH"),
    ({"id": "T03", "amount": 75.25, "gw": None}, "MISSING_IN_GATEWAY"),
    ({"id": "T04", "amount": 60.00, "ledger": None}, "MISSING_IN_LEDGER"),
    ({"id": "T05", "amount": 42.10, "bank": None}, "MISSING_IN_BANK"),
    ({"id": "T06", "amount": 20.00, "gw": [20.00, 20.00]}, "DUPLICATE"),
    ({"id": "T07", "amount": 310.00, "delay_days": 5}, "DELAYED_SETTLEMENT"),
    ({"id": "T08", "amount": 10.00, "bank": 10.005}, "MATCHED"),          # within 0.01 tolerance
    ({"id": "T10", "amount": 55.00, "bank_currency": "EUR"}, "AMOUNT_MISMATCH"),  # currency mismatch
    ({"id": "T11", "amount": 30.00, "gw": [30.00, 30.00], "delay_days": 6}, "DUPLICATE"),
    ({"id": "T12", "amount": 99.99, "bank": 98.99}, "AMOUNT_MISMATCH"),
    ({"id": "T13", "amount": 5.00, "delay_days": 2}, "MATCHED"),           # exactly at SLA
]
FAILED_CASE = {"id": "T09", "amount": 15.00, "core_status": "FAILED", "gw_status": "FAILED", "ledger": None, "bank": None}
