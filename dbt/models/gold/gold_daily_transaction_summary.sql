-- Daily volume, value and outcome mix (USD-normalised).
with tx as (select * from {{ source('silver', 'transactions') }})
select
    cast(created_date as date)                                                     as txn_date,
    count(*)                                                                       as total_transactions,
    count(*) filter (where status_resolved = 'SUCCESS')                            as successful_transactions,
    count(*) filter (where status_resolved = 'FAILED')                             as failed_transactions,
    count(*) filter (where status_resolved not in ('SUCCESS', 'FAILED'))           as unresolved_transactions,
    count(*) filter (where not status_valid)                                       as invalid_status_records,
    round(coalesce(sum(amount_usd) filter (where status_resolved = 'SUCCESS'), 0), 2) as processed_value_usd,
    round(coalesce(sum(amount_usd) filter (where status_resolved = 'FAILED'), 0), 2)  as failed_value_usd,
    round(avg(amount_usd) filter (where status_resolved = 'SUCCESS'), 2)           as avg_ticket_usd,
    count(distinct customer_id)                                                    as active_customers,
    round(count(*) filter (where status_resolved = 'SUCCESS') * 1.0 / count(*), 4) as success_rate
from tx
group by 1
order by 1
