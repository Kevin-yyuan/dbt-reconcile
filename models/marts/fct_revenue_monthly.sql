-- The one revenue model every report reads (Episode 5's fix).
-- Definition: net revenue, fiscal month (4-5-4 calendar), US dollars at the
-- fiscal month's average rate. Owner: finance. See _marts.yml.

with orders as (
    select
        o.order_id,
        c.fiscal_month,
        o.amount,
        o.currency
    from {{ ref('stg_sales_orders') }} as o
    inner join {{ ref('fiscal_calendar') }} as c
        on c.calendar_date = o.order_date
)

select
    orders.fiscal_month                                as revenue_month,
    count(*)                                           as orders,
    round(sum(orders.amount * fx.rate_to_usd), 2)      as revenue_usd
from orders
inner join {{ ref('fx_rates') }} as fx
    on  fx.fiscal_month = orders.fiscal_month
    and fx.currency     = orders.currency
group by orders.fiscal_month
