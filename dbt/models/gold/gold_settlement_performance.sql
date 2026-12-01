-- Weekly settlement timeliness per bank (SLA tracking).
with r as (
    select * from {{ source('recon', 'reconciliation_results') }} where settlement_date is not null
)
select
    bank_name,
    cast(date_trunc('week', settlement_date) as date)                    as week_start,
    count(*)                                                             as settlements,
    round(sum(bank_amount * usd_rate), 2)                                as settled_value_usd,
    round(avg(settlement_delay_days), 2)                                 as avg_delay_days,
    quantile_cont(settlement_delay_days, 0.95)                           as p95_delay_days,
    max(settlement_delay_days)                                           as max_delay_days,
    count(*) filter (where recon_status = 'DELAYED_SETTLEMENT')          as delayed_settlements,
    round(1 - count(*) filter (where recon_status = 'DELAYED_SETTLEMENT') * 1.0 / count(*), 4) as on_time_rate
from r
group by 1, 2
order by 1, 2
