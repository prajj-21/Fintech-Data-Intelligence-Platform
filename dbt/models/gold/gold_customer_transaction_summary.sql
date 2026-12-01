-- One row per customer: behaviour, refunds, disputes, exceptions and review flags.
with c as (select * from {{ source('silver', 'customers') }}),
tx as (select * from {{ source('silver', 'transactions') }}),
fx as (select * from {{ source('silver', 'fx_rates') }}),
t as (
    select customer_id,
        count(*)                                                      as total_transactions,
        count(*) filter (where status_resolved = 'SUCCESS')           as successful_transactions,
        count(*) filter (where status_resolved = 'FAILED')            as failed_transactions,
        round(coalesce(sum(amount_usd) filter (where status_resolved = 'SUCCESS'), 0), 2) as lifetime_value_usd,
        round(avg(amount_usd) filter (where status_resolved = 'SUCCESS'), 2)              as avg_ticket_usd,
        min(created_at) as first_transaction_at,
        max(created_at) as last_transaction_at,
        count(distinct merchant_id) as distinct_merchants
    from tx group by 1
),
rf as (
    select r.customer_id, count(*) as refunds, round(sum(r.refund_amount * fx.usd_rate), 2) as refund_value_usd
    from {{ source('silver', 'refunds') }} r left join fx using (currency) group by 1
),
dp as (select customer_id, count(*) as disputes from {{ source('silver', 'disputes') }} group by 1),
an as (select customer_id, count(*) as anomaly_flags, max(risk_score) as max_risk_score
       from {{ source('analytics', 'anomalies') }} group by 1),
ex as (select customer_id, count(*) as recon_exceptions
       from {{ source('recon', 'reconciliation_results') }} where recon_status <> 'MATCHED' group by 1)
select
    c.customer_id, c.full_name, c.country, c.segment, c.risk_tier, c.kyc_status,
    coalesce(t.total_transactions, 0)      as total_transactions,
    coalesce(t.successful_transactions, 0) as successful_transactions,
    coalesce(t.failed_transactions, 0)     as failed_transactions,
    coalesce(t.lifetime_value_usd, 0)      as lifetime_value_usd,
    t.avg_ticket_usd, t.first_transaction_at, t.last_transaction_at, coalesce(t.distinct_merchants, 0) as distinct_merchants,
    coalesce(rf.refunds, 0)                as refunds,
    coalesce(rf.refund_value_usd, 0)       as refund_value_usd,
    coalesce(dp.disputes, 0)               as disputes,
    coalesce(ex.recon_exceptions, 0)       as recon_exceptions,
    coalesce(an.anomaly_flags, 0)          as anomaly_flags,
    coalesce(an.max_risk_score, 0)         as max_risk_score,
    round(coalesce(t.failed_transactions, 0) * 1.0 / nullif(t.total_transactions, 0), 4) as failure_rate
from c
left join t using (customer_id)
left join rf using (customer_id)
left join dp using (customer_id)
left join an using (customer_id)
left join ex using (customer_id)
order by lifetime_value_usd desc, customer_id
