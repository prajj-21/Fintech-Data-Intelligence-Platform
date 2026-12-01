# Business impact report

Generated from pipeline run `run_20261201T093503` (seed 42, Silver engine `pandas`, Gold runner `dbt`).

> **Scope note.** All data is synthetic and generated with known, injected issues. The figures below describe what the platform *detected* in that data. They are not claims about savings or performance improvements at any real company, and no such improvements are projected.

## What the platform processed

| Measure | Value |
|---|---|
| Transactions | 50,000 |
| Successful / failed | 45,602 / 4,395 |
| Processed value | USD 5,732,983.04 |
| Period | 2026-01-01 to 2026-04-30 |
| End-to-end pipeline runtime | 13.3 s (single machine, no cluster) |

## Reconciliation

45,605 transactions had at least one money movement and were reconciled three ways. **95.30% matched automatically**; 2,143 exceptions carrying USD 200,800.05 were routed to owner teams with an explanation and next step.

| Outcome | Transactions | Amount at risk (USD) |
|---|---:|---:|
| MATCHED | 43,462 | 0.00 |
| DELAYED_SETTLEMENT | 912 | 112,220.37 |
| AMOUNT_MISMATCH | 456 | 4,332.45 |
| MISSING_IN_BANK | 274 | 27,754.90 |
| MISSING_IN_LEDGER | 182 | 18,707.37 |
| DUPLICATE | 182 | 20,707.98 |
| MISSING_IN_GATEWAY | 137 | 17,076.98 |

Because the generator records every injected issue, accuracy is measurable: the engine's classification agreed with the ground truth for **100% of reconcilable transactions** (verified by `tests/test_reconciliation_accuracy.py`).

## Risk signals

| Pattern | Flags |
|---|---:|
| UNEXPECTED_SETTLEMENT_DELAY | 671 |
| REPEATED_TRANSACTION | 123 |
| UNUSUALLY_HIGH_TRANSACTION | 54 |
| MULTIPLE_FAILED_PAYMENTS | 25 |
| ABNORMAL_REFUND_PATTERN | 19 |

All flags are marked *requires review*; none is presented as confirmed fraud.

## Data quality

74 rules evaluated: 65 passed, 7 warnings, 2 failures. Weighted quality score: 0.9990.

## Findings and recommended actions

### Possible double charges to customers (HIGH)

182 transactions were captured more than once by the gateway; 98 of them already have a DUPLICATE_CHARGE dispute.

**Impact:** USD 20,708 potentially over-collected from customers; disputes add chargeback fees and reputational risk.

**Action:** Confirm with the gateway and proactively refund confirmed duplicates before disputes escalate; check idempotency keys on retry logic.

### Data quality rules breaching thresholds (HIGH)

2 ERROR rules failed and 7 WARN rules breached out of 74 checks. Failures: transactions.amount not_null (101); transactions.status accepted_values (500).

**Impact:** Poor source data forces imputation and manual work and can hide reconciliation issues.

**Action:** Raise data contracts with the owning source teams; prioritise status-code standardisation at source.

### Captured payments missing from the internal ledger (HIGH)

182 successful captures have no ledger entry.

**Impact:** USD 18,707 of merchant payables are not recorded, understating liabilities.

**Action:** Re-run the ledger posting job for affected IDs and add a completeness control between gateway and ledger.

### Auto-reconciliation rate vs target (HIGH)

95.30% of 45,605 reconcilable transactions matched across gateway, ledger and bank (target 99%); 2,143 exceptions remain open.

**Impact:** USD 200,800 is tied up in open exceptions and needs manual investigation.

**Action:** Work the exception queue by priority rank; review matching tolerances only if exceptions are confirmed false positives.

### Captured funds not received from banks (HIGH)

274 captured and ledger-posted transactions have no bank settlement; largest exposure is INR (107 txns, USD 9,423).

**Impact:** USD 27,755 of outstanding settlements: a direct cash-flow and receivable risk.

**Action:** Open settlement enquiries with acquiring banks using batch references; age and escalate per bank.

### Amount mismatches between systems (MEDIUM)

456 transactions disagree on amount beyond tolerance. The system that disagrees with the other two is: bank 228, ledger 228. Bank is the most frequent source.

**Impact:** Absolute differences total USD 4,332; uncorrected, they misstate the general ledger.

**Action:** Book adjustment entries after source-document review and start root-cause analysis with the bank system.

### Payment method with lowest success rate (MEDIUM)

BANK_TRANSFER succeeds 87.71% of the time vs 91.20% overall (876 failed attempts).

**Impact:** Failed attempts across all methods represent USD 524,972 of customer intent not converted.

**Action:** Analyse decline codes for BANK_TRANSFER and consider smart retries or routing to an alternative method.

### Behavioural anomalies awaiting review (MEDIUM)

892 statistical flags raised: unexpected settlement delay (671), repeated transaction (123), unusually high transaction (54), multiple failed payments (25), abnormal refund pattern (19); 512 rated HIGH.

**Impact:** Flags are signals, not confirmed fraud; unreviewed HIGH flags represent unassessed risk.

**Action:** Assign HIGH flags to the risk team for review; feed confirmed outcomes back to tune thresholds.

### Settlement SLA performance by bank (MEDIUM)

Rhein Settlement has the lowest on-time rate (97.3%, 66 late, worst 15 days) vs best performer Indus Clearing (98.5%). SLA is T+2.

**Impact:** Late settlements delay merchant payouts and increase working-capital needs.

**Action:** Review the SLA clause with Rhein Settlement and monitor weekly on-time rate in this dashboard.

### Refund concentration by merchant category (LOW)

Refunds total USD 181,545 (3.17% of GMV). FASHION has the highest refund share at 5.37% of its GMV.

**Impact:** High refund ratios erode net revenue and can signal product, fulfilment or abuse issues.

**Action:** Review top refunding merchants in FASHION and the abnormal-refund customers flagged in Anomaly Monitoring.

### GMV trend and take rate (INFO)

Average daily GMV in Apr 2026 was USD 47,681, -0.9% vs Mar 2026 (day-count normalised). Net take rate over the period is 51 bps (MDR USD 80,564, net of processing cost USD 29,487).

**Impact:** Take rate shows how much of processed value the platform retains after bank/scheme costs.

**Action:** Track take rate by payment method; low-margin, high-volume methods merit a pricing review.

## How this maps to the original business problems

| Problem | Capability that addresses it | Evidence in this run |
|---|---|---|
| Transactions not matching across systems | Three-way deterministic reconciliation | 2,143 exceptions isolated with explanations |
| Incorrect settlement amounts | Tolerance-based amount comparison with odd-one-out attribution | 456 mismatches |
| Duplicate transactions | Replay de-duplication in Silver + business-duplicate detection | 182 double captures flagged |
| Delayed settlements | SLA rule + per-bank z-score | 912 late settlements |
| Missing transaction records | Missing-in-gateway / ledger / bank detection | 593 gaps |
| Suspicious patterns | Explainable anomaly detection | 892 review flags |
| Manual reconciliation | Prioritised exception queue with owner and action | runs end-to-end in one command |
