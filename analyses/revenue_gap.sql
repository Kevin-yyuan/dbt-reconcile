-- Episode 5: why the dashboard says 4.82M and finance says 4.10M.
-- Don't pick a winner. Walk from one definition to the other, one step at a time.
-- Run with: dbt show --select revenue_gap

with nov as (
    select
        o.amount,
        o.currency,
        c.calendar_month,
        c.fiscal_month,
        fx.rate_to_usd
    from {{ ref('stg_sales_orders') }} as o
    inner join {{ ref('fiscal_calendar') }} as c
        on c.calendar_date = o.order_date
    inner join {{ ref('fx_rates') }} as fx
        on  fx.fiscal_month = c.fiscal_month
        and fx.currency     = o.currency
    where c.calendar_month = '2026-11' or c.fiscal_month = '2026-11'
),

steps as (
    select 1 as step, 'Dashboard: calendar November, amounts as typed' as definition,
           sum(amount) filter (where calendar_month = '2026-11') as revenue
    from nov
    union all
    select 2, 'Switch to fiscal November (Nov 1-28): Nov 29-30 move to fiscal December',
           sum(amount) filter (where fiscal_month = '2026-11')
    from nov
    union all
    select 3, 'Convert CAD to USD at the fiscal month''s rate: finance''s number',
           round(sum(amount * rate_to_usd) filter (where fiscal_month = '2026-11'), 2)
    from nov
)

select
    step,
    definition,
    revenue,
    revenue - lag(revenue) over (order by step) as change
from steps
order by step
