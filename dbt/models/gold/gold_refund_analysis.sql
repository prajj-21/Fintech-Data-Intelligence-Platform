-- Monthly refunds by reason/status and refund rate against the month's GMV.
with rf as (select * from {{ source('silver', 'refunds') }}),
tx as (select * from {{ source('silver', 'transactions') }}),
fx as (select * from {{ source('silver', 'fx_rates') }}),
monthly_gmv as (
    select cast(date_trunc('month', created_date) as date) as month, sum(amount_usd) as gmv_usd
    from tx where status_resolved = 'SUCCESS' group by 1
),
agg as (
    select
        cast(date_trunc('month', rf.requested_at) as date)            as month,
        rf.reason,
        rf.refund_status,
        coalesce(tx.merchant_category, 'UNKNOWN')                     as merchant_category,
        count(*)                                                      as refunds,
        round(sum(rf.refund_amount * fx.usd_rate), 2)                 as refund_value_usd,
        count(*) filter (where rf.refund_amount >= tx.amount - 0.01)  as full_refunds
    from rf
    left join tx on tx.transaction_id = rf.transaction_id
    left join fx on fx.currency = rf.currency
    group by 1, 2, 3, 4
)
select agg.*, round(agg.refund_value_usd / nullif(m.gmv_usd, 0), 6) as share_of_month_gmv
from agg left join monthly_gmv m using (month)
order by 1, 2, 3, 4
