# Data model

## Source entities (Silver) and relationships

```mermaid
erDiagram
  CUSTOMERS ||--o{ TRANSACTIONS : initiates
  MERCHANTS ||--o{ TRANSACTIONS : receives
  TRANSACTIONS ||--o{ GATEWAY_RECORDS : "captured as (0, 1 or duplicate)"
  TRANSACTIONS ||--o| LEDGER_RECORDS : "posted as"
  TRANSACTIONS ||--o| BANK_SETTLEMENTS : "settled as"
  TRANSACTIONS ||--o{ REFUNDS : "refunded by"
  TRANSACTIONS ||--o{ DISPUTES : "disputed by"
  FX_RATES ||--o{ TRANSACTIONS : converts

  CUSTOMERS { string customer_id PK
              string full_name
              string email
              bool email_valid
              string country
              string segment
              string kyc_status
              string risk_tier
              string preferred_currency }
  MERCHANTS { string merchant_id PK
              string merchant_name
              string merchant_category
              string merchant_country }
  TRANSACTIONS { string transaction_id PK
                 string customer_id FK
                 string merchant_id FK
                 double amount
                 bool amount_imputed
                 string currency
                 double amount_usd
                 string payment_method
                 string channel
                 string status_raw
                 string status
                 string status_resolved
                 timestamp created_at }
  GATEWAY_RECORDS { string gateway_ref PK
                    string transaction_id FK
                    double amount
                    double mdr_fee
                    string gateway_status
                    string card_network
                    timestamp processed_at }
  LEDGER_RECORDS { string ledger_entry_id PK
                   string transaction_id FK
                   string account_id
                   double amount
                   timestamp posted_at }
  BANK_SETTLEMENTS { string settlement_id PK
                     string transaction_id FK
                     string bank_name
                     string batch_id
                     double gross_amount
                     double bank_fee
                     double net_amount
                     date settlement_date }
  REFUNDS { string refund_id PK
            string transaction_id FK
            double refund_amount
            string reason
            string refund_status }
  DISPUTES { string dispute_id PK
             string transaction_id FK
             double disputed_amount
             string reason
             string dispute_status }
  FX_RATES { string currency PK
             double usd_rate }
```

`transaction_id` is the shared business key across all systems (the reconciliation `match_key`, configurable).

## Derived entities

```mermaid
erDiagram
  TRANSACTIONS ||--o| RECONCILIATION_RESULTS : "reconciled into"
  RECONCILIATION_RESULTS ||--o| EXCEPTION_MANAGEMENT : "exceptions become"
  TRANSACTIONS ||--o{ ANOMALIES : "may raise"
  CUSTOMERS ||--o{ ANOMALIES : "may raise (customer-level)"
  CUSTOMERS ||--|| CUSTOMER_TRANSACTION_SUMMARY : summarised
  DQ_RULE_RESULTS ||--o{ DQ_FAILED_SAMPLES : evidences
```

## Layers

| Layer | Schema(s) | Grain | Purpose |
|---|---|---|---|
| Raw | files in `data/raw` | as delivered | Immutable source extracts (+ `_ground_truth`) |
| Bronze | `bronze` | one row per raw row (replays included) | Audit copy, all text, lineage columns |
| Silver | `silver` (+ Parquet in `data/silver`) | one row per business entity | Typed, standardised, de-duplicated, flagged |
| Platform | `recon`, `analytics`, `dq`, `ops` | per payment / flag / rule / step | Engine outputs and run metadata |
| Gold | `gold` | aggregates and work queues | Analytics, KPIs, insights |

## Gold models

| Model | Grain | Key measures |
|---|---|---|
| `gold_daily_transaction_summary` | day | volume, success/failure counts, processed value, success rate |
| `gold_payment_success_rate` | week × method × channel | attempts, successes, success rate |
| `gold_settlement_reconciliation` | day × outcome | transactions, reference value, value at risk, differences |
| `gold_revenue_analysis` | month × category × currency × method | GMV, MDR revenue, processing cost, net revenue |
| `gold_refund_analysis` | month × reason × status × category | refunds, value, share of GMV |
| `gold_customer_transaction_summary` | customer | lifetime value, failures, refunds, disputes, exceptions, flags |
| `gold_exception_management` | exception | type, severity, priority, owner, action, age, dispute link |
| `gold_settlement_performance` | bank × week | avg / p95 / max delay, on-time rate |
| `gold_kpi_overview` | single row | executive KPIs |
| `business_insights` | insight | finding, impact, action (written by the insight engine) |

Column-level detail: [DATA_DICTIONARY.md](DATA_DICTIONARY.md).
