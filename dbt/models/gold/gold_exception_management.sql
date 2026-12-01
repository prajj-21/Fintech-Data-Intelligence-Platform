-- Actionable work queue of reconciliation exceptions, prioritised for operations.
with r as (select * from {{ source('recon', 'reconciliation_results') }} where recon_status <> 'MATCHED'),
as_of as (select max(cast(created_date as date)) + 21 as as_of_date from {{ source('silver', 'transactions') }}),
dp as (
    select transaction_id, any_value(dispute_status) as dispute_status, any_value(reason) as dispute_reason
    from {{ source('silver', 'disputes') }} group by 1
)
select
    r.transaction_id,
    r.recon_status                                         as exception_type,
    r.severity,
    case r.severity when 'HIGH' then 1 when 'MEDIUM' then 2 else 3 end as priority_rank,
    r.owner_team,
    r.recommended_action,
    r.explanation,
    r.secondary_flags,
    r.customer_id,
    r.merchant_id,
    r.payment_method,
    cast(r.created_date as date)                           as txn_date,
    datediff('day', cast(r.created_date as date), as_of.as_of_date) as age_days,
    r.currency,
    r.gateway_amount, r.ledger_amount, r.bank_amount,
    r.max_amount_diff,
    r.amount_at_risk_usd,
    r.bank_name,
    r.settlement_delay_days,
    dp.dispute_status,
    dp.dispute_reason,
    'OPEN'                                                 as case_status
from r
cross join as_of
left join dp on dp.transaction_id = r.transaction_id
order by priority_rank, r.amount_at_risk_usd desc, r.transaction_id
