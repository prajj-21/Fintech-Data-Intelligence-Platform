-- Weekly authorisation success rate by payment method and channel.
with tx as (select * from {{ source('silver', 'transactions') }})
select
    cast(date_trunc('week', created_date) as date)                    as week_start,
    payment_method,
    coalesce(channel, 'UNKNOWN')                                      as channel,
    count(*)                                                          as attempts,
    count(*) filter (where status_resolved = 'SUCCESS')               as successes,
    count(*) filter (where status_resolved = 'FAILED')                as failures,
    round(count(*) filter (where status_resolved = 'SUCCESS') * 1.0 / count(*), 4) as success_rate
from tx
group by 1, 2, 3
order by 1, 2, 3
