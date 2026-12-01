-- Daily reconciliation outcome by status with value at risk.
with r as (select * from {{ source('recon', 'reconciliation_results') }})
select
    cast(created_date as date)                          as txn_date,
    recon_status,
    count(*)                                            as transactions,
    round(sum(reference_amount_usd), 2)                 as reference_value_usd,
    round(sum(amount_at_risk_usd), 2)                   as amount_at_risk_usd,
    round(avg(settlement_delay_days), 2)                as avg_settlement_delay_days,
    round(sum(max_amount_diff * usd_rate), 2)           as total_amount_difference_usd
from r
group by 1, 2
order by 1, 2
