-- Monthly GMV and platform revenue: MDR charged to merchants minus bank/scheme cost.
with tx as (
    select * from {{ source('silver', 'transactions') }} where status_resolved = 'SUCCESS'
),
gw as (  -- first successful capture only (duplicates must not inflate revenue)
    select transaction_id, mdr_fee
    from {{ source('silver', 'gateway_records') }}
    where gateway_status = 'SUCCESS'
    qualify row_number() over (partition by transaction_id order by processed_at, gateway_ref) = 1
),
bk as (
    select transaction_id, bank_fee
    from {{ source('silver', 'bank_settlements') }}
    qualify row_number() over (partition by transaction_id order by settlement_date, settlement_id) = 1
),
fx as (select * from {{ source('silver', 'fx_rates') }})
select
    cast(date_trunc('month', tx.created_date) as date)               as month,
    coalesce(tx.merchant_category, 'UNKNOWN')                         as merchant_category,
    tx.currency,
    tx.payment_method,
    count(*)                                                          as transactions,
    round(sum(tx.amount_usd), 2)                                      as gmv_usd,
    round(sum(coalesce(gw.mdr_fee, 0) * fx.usd_rate), 2)              as mdr_revenue_usd,
    round(sum(coalesce(bk.bank_fee, 0) * fx.usd_rate), 2)             as processing_cost_usd,
    round(sum((coalesce(gw.mdr_fee, 0) - coalesce(bk.bank_fee, 0)) * fx.usd_rate), 2) as net_revenue_usd
from tx
left join gw on gw.transaction_id = tx.transaction_id
left join bk on bk.transaction_id = tx.transaction_id
left join fx on fx.currency = tx.currency
group by 1, 2, 3, 4
order by 1, 2, 3, 4
