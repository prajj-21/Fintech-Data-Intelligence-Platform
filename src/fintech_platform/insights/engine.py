"""Rule-based business insights generated from Gold tables.

Insights only describe what is observed in the data (counts, values, rates).
They never claim or project performance improvements.
"""
from __future__ import annotations

from typing import Any

import duckdb
import pandas as pd

from fintech_platform.logging_utils import get_logger

log = get_logger("insights")
SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}


def _usd(v: float) -> str:
    return f"USD {v:,.0f}" if abs(v) >= 100 else f"USD {v:,.2f}"


class InsightEngine:
    def __init__(self, con: duckdb.DuckDBPyConnection, cfg: dict[str, Any]):
        self.con = con
        self.cfg = cfg
        self.items: list[dict[str, Any]] = []

    def q(self, sql: str) -> pd.DataFrame:
        return self.con.execute(sql).df()

    def add(self, category, severity, title, finding, impact, action, metric_name, metric_value):
        self.items.append({"category": category, "severity": severity, "title": title, "finding": finding,
                           "business_impact": impact, "recommended_action": action,
                           "metric_name": metric_name, "metric_value": float(metric_value)})

    # ------------------------------------------------------------------ rules
    def reconciliation_rate(self):
        k = self.q("select * from gold.gold_kpi_overview").iloc[0]
        target = float(self.cfg["quality"]["reconciliation_rate_target"])
        rate = float(k["reconciliation_rate"])
        sev = "HIGH" if rate < target else "INFO"
        self.add("Reconciliation", sev, "Auto-reconciliation rate vs target",
                 f"{rate:.2%} of {int(k['reconciled_universe']):,} reconcilable transactions matched across gateway, "
                 f"ledger and bank (target {target:.0%}); {int(k['open_exceptions']):,} exceptions remain open.",
                 f"{_usd(k['value_at_risk_usd'])} is tied up in open exceptions and needs manual investigation.",
                 "Work the exception queue by priority rank; review matching tolerances only if exceptions are "
                 "confirmed false positives.", "reconciliation_rate", rate)

    def outstanding_settlements(self):
        d = self.q("""select currency, count(*) n, sum(reference_amount_usd) v
                      from recon.reconciliation_results where recon_status='MISSING_IN_BANK'
                      group by 1 order by v desc""")
        if d.empty:
            return
        top = d.iloc[0]
        self.add("Treasury", "CRITICAL" if d["v"].sum() > 50_000 else "HIGH", "Captured funds not received from banks",
                 f"{int(d['n'].sum()):,} captured and ledger-posted transactions have no bank settlement; "
                 f"largest exposure is {top['currency']} ({int(top['n'])} txns, {_usd(top['v'])}).",
                 f"{_usd(d['v'].sum())} of outstanding settlements: a direct cash-flow and receivable risk.",
                 "Open settlement enquiries with acquiring banks using batch references; age and escalate per bank.",
                 "outstanding_settlement_usd", d["v"].sum())

    def duplicates(self):
        d = self.q("""select count(*) n, coalesce(sum(r.amount_at_risk_usd),0) v,
                             count(*) filter (where e.dispute_reason='DUPLICATE_CHARGE') disputed
                      from recon.reconciliation_results r
                      left join gold.gold_exception_management e using (transaction_id)
                      where r.recon_status='DUPLICATE'""").iloc[0]
        if d["n"] == 0:
            return
        self.add("Customer Experience", "HIGH", "Possible double charges to customers",
                 f"{int(d['n'])} transactions were captured more than once by the gateway; {int(d['disputed'])} of "
                 f"them already have a DUPLICATE_CHARGE dispute.",
                 f"{_usd(d['v'])} potentially over-collected from customers; disputes add chargeback fees and "
                 "reputational risk.",
                 "Confirm with the gateway and proactively refund confirmed duplicates before disputes escalate; "
                 "check idempotency keys on retry logic.", "duplicate_count", d["n"])

    def mismatches(self):
        d = self.q("""select mismatch_source, count(*) n, sum(amount_at_risk_usd) v
                      from recon.reconciliation_results where recon_status='AMOUNT_MISMATCH'
                      group by 1 order by n desc""")
        if d.empty:
            return
        parts = ", ".join(f"{r.mismatch_source.lower()} {int(r.n)}" for r in d.itertuples())
        top = d.iloc[0]
        self.add("Finance", "MEDIUM", "Amount mismatches between systems",
                 f"{int(d['n'].sum())} transactions disagree on amount beyond tolerance. The system that disagrees "
                 f"with the other two is: {parts}. {top['mismatch_source'].title()} is the most frequent source.",
                 f"Absolute differences total {_usd(d['v'].sum())}; uncorrected, they misstate the general ledger.",
                 f"Book adjustment entries after source-document review and start root-cause analysis with the "
                 f"{top['mismatch_source'].lower()} system.", "mismatch_value_usd", d["v"].sum())

    def ledger_gaps(self):
        d = self.q("""select count(*) n, sum(reference_amount_usd) v from recon.reconciliation_results
                      where recon_status='MISSING_IN_LEDGER'""").iloc[0]
        if d["n"] == 0:
            return
        self.add("Finance", "HIGH", "Captured payments missing from the internal ledger",
                 f"{int(d['n'])} successful captures have no ledger entry.",
                 f"{_usd(d['v'])} of merchant payables are not recorded, understating liabilities.",
                 "Re-run the ledger posting job for affected IDs and add a completeness control between gateway "
                 "and ledger.", "ledger_gap_usd", d["v"])

    def settlement_sla(self):
        d = self.q("""select bank_name, sum(settlements) s, sum(delayed_settlements) dl,
                             1 - sum(delayed_settlements)*1.0/sum(settlements) on_time, max(max_delay_days) worst
                      from gold.gold_settlement_performance group by 1 order by on_time""")
        if d.empty:
            return
        w, b = d.iloc[0], d.iloc[-1]
        sla = self.cfg["reconciliation"]["settlement_sla_days"]
        self.add("Treasury", "MEDIUM" if w["on_time"] > 0.95 else "HIGH", "Settlement SLA performance by bank",
                 f"{w['bank_name']} has the lowest on-time rate ({w['on_time']:.1%}, {int(w['dl'])} late, worst "
                 f"{int(w['worst'])} days) vs best performer {b['bank_name']} ({b['on_time']:.1%}). SLA is T+{sla}.",
                 "Late settlements delay merchant payouts and increase working-capital needs.",
                 f"Review the SLA clause with {w['bank_name']} and monitor weekly on-time rate in this dashboard.",
                 "worst_bank_on_time_rate", w["on_time"])

    def success_rates(self):
        d = self.q("""select payment_method, sum(attempts) a, sum(successes) s, sum(successes)*1.0/sum(attempts) r
                      from gold.gold_payment_success_rate group by 1 order by r""")
        overall = d["s"].sum() / d["a"].sum()
        lo = d.iloc[0]
        fv = self.q("select sum(failed_value_usd) v from gold.gold_daily_transaction_summary").iloc[0]["v"]
        self.add("Payments", "MEDIUM" if lo["r"] < overall - 0.02 else "LOW", "Payment method with lowest success rate",
                 f"{lo['payment_method']} succeeds {lo['r']:.2%} of the time vs {overall:.2%} overall "
                 f"({int(lo['a'] - lo['s']):,} failed attempts).",
                 f"Failed attempts across all methods represent {_usd(fv)} of customer intent not converted.",
                 f"Analyse decline codes for {lo['payment_method']} and consider smart retries or routing to an "
                 "alternative method.", "lowest_method_success_rate", lo["r"])

    def refunds(self):
        d = self.q("""select merchant_category, sum(refund_value_usd) v, sum(refunds) n
                      from gold.gold_refund_analysis group by 1 order by v desc""")
        gmv = self.q("""select merchant_category, sum(gmv_usd) g from gold.gold_revenue_analysis group by 1""")
        d = d.merge(gmv, on="merchant_category", how="left")
        d["share"] = d["v"] / d["g"]
        top = d.sort_values("share", ascending=False).iloc[0]
        total_share = d["v"].sum() / d["g"].sum()
        self.add("Refunds", "LOW" if total_share < 0.05 else "MEDIUM", "Refund concentration by merchant category",
                 f"Refunds total {_usd(d['v'].sum())} ({total_share:.2%} of GMV). {top['merchant_category']} has the "
                 f"highest refund share at {top['share']:.2%} of its GMV.",
                 "High refund ratios erode net revenue and can signal product, fulfilment or abuse issues.",
                 f"Review top refunding merchants in {top['merchant_category']} and the abnormal-refund customers "
                 "flagged in Anomaly Monitoring.", "refund_share_of_gmv", total_share)

    def anomalies(self):
        d = self.q("select anomaly_type, count(*) n, count(*) filter (where severity='HIGH') h from analytics.anomalies group by 1 order by n desc")
        if d.empty:
            return
        parts = ", ".join(f"{r.anomaly_type.replace('_', ' ').lower()} ({r.n})" for r in d.itertuples())
        self.add("Risk", "MEDIUM", "Behavioural anomalies awaiting review",
                 f"{int(d['n'].sum())} statistical flags raised: {parts}; {int(d['h'].sum())} rated HIGH.",
                 "Flags are signals, not confirmed fraud; unreviewed HIGH flags represent unassessed risk.",
                 "Assign HIGH flags to the risk team for review; feed confirmed outcomes back to tune thresholds.",
                 "anomaly_flags", d["n"].sum())

    def data_quality(self):
        d = self.q("select * from dq.rule_results")
        fails = d.loc[d["status"] == "FAIL"]
        warns = d.loc[d["status"] == "WARN"]
        if fails.empty and warns.empty:
            return
        names = "; ".join(f"{r.table_name}.{r.column_name} {r.check_type.lower()} ({r.failed_records})" for r in fails.itertuples())
        self.add("Data Quality", "HIGH" if len(fails) else "LOW", "Data quality rules breaching thresholds",
                 f"{len(fails)} ERROR rules failed and {len(warns)} WARN rules breached out of {len(d)} checks."
                 + (f" Failures: {names}." if names else ""),
                 "Poor source data forces imputation and manual work and can hide reconciliation issues.",
                 "Raise data contracts with the owning source teams; prioritise status-code standardisation at source.",
                 "failed_rules", len(fails))

    def revenue(self):
        d = self.q("""select cast(date_trunc('month', txn_date) as date) as month_start, count(*) as days,
                             sum(processed_value_usd) as gmv, avg(processed_value_usd) as daily
                      from gold.gold_daily_transaction_summary group by 1 order by 1""")
        d["full"] = d["days"] == pd.to_datetime(d["month_start"]).dt.days_in_month
        full = d.loc[d["full"]]
        tot = self.q("select sum(gmv_usd) as gmv, sum(net_revenue_usd) as net, sum(mdr_revenue_usd) as mdr from gold.gold_revenue_analysis").iloc[0]
        margin = tot["net"] / tot["gmv"]
        trend = ""
        if len(full) >= 2:
            last, prev = full.iloc[-1], full.iloc[-2]
            chg = (last["daily"] - prev["daily"]) / prev["daily"]
            trend = (f"Average daily GMV in {pd.Timestamp(last['month_start']):%b %Y} was {_usd(last['daily'])}, "
                     f"{chg:+.1%} vs {pd.Timestamp(prev['month_start']):%b %Y} (day-count normalised). ")
        self.add("Revenue", "INFO", "GMV trend and take rate",
                 trend + f"Net take rate over the period is {margin * 1e4:.0f} bps "
                 f"(MDR {_usd(tot['mdr'])}, net of processing cost {_usd(tot['net'])}).",
                 "Take rate shows how much of processed value the platform retains after bank/scheme costs.",
                 "Track take rate by payment method; low-margin, high-volume methods merit a pricing review.",
                 "net_take_rate", margin)

    def run(self) -> pd.DataFrame:
        for rule in (self.reconciliation_rate, self.outstanding_settlements, self.duplicates, self.ledger_gaps,
                     self.mismatches, self.settlement_sla, self.success_rates, self.refunds, self.anomalies,
                     self.data_quality, self.revenue):
            try:
                rule()
            except Exception:  # one broken rule must not hide the others
                log.exception("Insight rule %s failed", rule.__name__)
        df = pd.DataFrame(self.items)
        df["_o"] = df["severity"].map(SEV_ORDER)
        df = df.sort_values(["_o", "category"], kind="mergesort").drop(columns="_o").reset_index(drop=True)
        df.insert(0, "insight_id", [f"IN{i:03d}" for i in range(1, len(df) + 1)])
        log.info("Generated %d insights", len(df))
        return df
