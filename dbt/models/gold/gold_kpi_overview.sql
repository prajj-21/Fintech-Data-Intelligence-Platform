-- Single-row executive KPI snapshot.
with tx as (select * from {{ source('silver', 'transactions') }}),
r as (select * from {{ source('recon', 'reconciliation_results') }}),
an as (select * from {{ source('analytics', 'anomalies') }}),
dq as (select * from {{ source('dq', 'rule_results') }})
select
    (select count(*) from tx)                                                        as total_transactions,
    (select count(*) from tx where status_resolved = 'SUCCESS')                      as successful_transactions,
    (select count(*) from tx where status_resolved = 'FAILED')                       as failed_transactions,
    (select round(sum(amount_usd), 2) from tx where status_resolved = 'SUCCESS')     as processed_value_usd,
    (select round(count(*) filter (where status_resolved = 'SUCCESS') * 1.0 / count(*), 4) from tx) as success_rate,
    (select count(*) from r)                                                         as reconciled_universe,
    (select count(*) from r where recon_status = 'MATCHED')                          as matched_transactions,
    (select round(count(*) filter (where recon_status = 'MATCHED') * 1.0 / count(*), 4) from r) as reconciliation_rate,
    (select count(*) from r where recon_status <> 'MATCHED')                         as open_exceptions,
    (select round(sum(amount_at_risk_usd), 2) from r where recon_status <> 'MATCHED') as value_at_risk_usd,
    (select round(coalesce(sum(reference_amount_usd), 0), 2) from r where recon_status = 'MISSING_IN_BANK') as outstanding_settlement_usd,
    (select count(*) from an)                                                        as anomaly_flags,
    (select count(*) from dq where status = 'FAIL')                                  as failed_quality_rules,
    (select min(cast(created_date as date)) from tx)                                 as period_start,
    (select max(cast(created_date as date)) from tx)                                 as period_end
