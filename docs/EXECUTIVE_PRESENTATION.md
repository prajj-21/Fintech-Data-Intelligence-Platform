---
marp: true
theme: default
paginate: true
style: |
  section { font-family: 'IBM Plex Sans', 'Segoe UI', sans-serif; color: #14213D; padding: 56px 64px; }
  h1 { color: #14213D; font-size: 1.7em; }
  h2 { color: #0F766E; font-size: 1.1em; font-weight: 500; }
  table { font-size: 0.72em; }
  strong { color: #0F766E; }
  footer { color: #5B6B82; }
footer: FinTech Data Intelligence Platform · synthetic data, seed 42
---

# Every payment, traced across four systems

## FinTech Data Intelligence Platform: executive briefing

- **Problem:** gateway, ledger, bank and customer records disagree; reconciliation is manual
- **Solution:** automated three-way reconciliation, risk signals and data-quality governance
- **Built with:** PySpark, dbt, DuckDB, Streamlit. Free software, laptop or Databricks

<!-- Speaker note: all figures in this deck come from the reference run on synthetic data with known injected issues. -->

---

# The cost of systems that don't agree

| Symptom | Business consequence |
|---|---|
| Captured but never settled | Cash shortfall, unreconciled receivables |
| Captured twice | Customer harm, disputes, chargeback fees |
| Wrong ledger amount | Misstated financial statements |
| Late bank settlement | Delayed merchant payouts, working capital |
| Suspicious behaviour unseen | Card testing, refund abuse go unchecked |
| Spreadsheet reconciliation | Slow, inconsistent, not auditable |

---

# How it works

**Bronze** lands every source untouched, with lineage
→ **Silver** (PySpark) cleans, standardises and removes replayed rows, flagging every repair
→ **Reconciliation** compares Gateway↔Ledger↔Bank and gives every payment one explained outcome
→ **Anomaly detection** uses robust statistics and rules, labelled *requires review*
→ **74 data-quality rules** run on every execution
→ **Gold** (dbt, 9 models, 15 tests) → dashboard and insights

All thresholds live in one config file. Same seed, same results.

---

# What it found (reference run)

| | |
|---|---|
| Transactions processed | **50,000** (USD 5.73M) |
| Auto-matched across all 3 systems | **95.30%** of 45,605 |
| Exceptions routed to owners | **2,143**, USD 200.8K at risk |
| Captured but not settled | 274 payments, USD 27.8K |
| Double captures | 182 (98 already disputed) |
| Risk flags for review | 892 |

Accuracy against the known injected issues: **100%** for every outcome class.

---

# From finding to action

| Exception | Owner | Next step |
|---|---|---|
| Missing in bank | Treasury | Settlement enquiry with batch reference |
| Duplicate capture | Payments Ops | Confirm and refund before dispute |
| Missing in ledger | Finance / GL | Post entry, add completeness control |
| Amount mismatch | Finance / GL | Adjustment entry; fix the odd-one-out system |
| Delayed settlement | Treasury | Track bank SLA, escalate repeat offenders |

Each exception carries a plain-English explanation and a side-by-side view of all three systems.

---

# Built to be trusted

- **60 automated tests**: known-answer cases, ground-truth accuracy, financial identities
- **PySpark = pandas**: identical Silver output, proven by test
- **dbt = built-in runner**: identical Gold output, proven by test
- **Repeatable**: identical results across runs for the same seed
- **Explainable**: no black-box models; every flag states method and threshold
- **Honest**: anomalies are signals, not fraud verdicts; no projected savings

---

# Next steps

1. Connect real extracts in place of the generator (same Bronze contract)
2. Run Silver on Databricks and publish Gold as Delta tables in Unity Catalog
3. Agree tolerances and SLA per bank with Finance and Treasury
4. Feed analyst decisions on flags back into threshold tuning
5. Schedule daily runs (Databricks Workflows) and alert on new HIGH exceptions

**Ask:** a two-week pilot on one month of production extracts.
