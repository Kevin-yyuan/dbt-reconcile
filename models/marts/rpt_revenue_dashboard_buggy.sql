-- Broken on purpose: the dashboard's "November revenue" (Episode 5).
-- Two quiet differences from the finance definition, neither of them an error
-- anyone would see in the SQL:
--   1. calendar month, not fiscal month (Nov 29-30 belong to fiscal December);
--   2. amounts summed as they were typed in, so CAD is counted as if it were USD.

select
    strftime(order_date, '%Y-%m') as revenue_month,
    count(*)                      as orders,
    sum(amount)                   as revenue_usd   -- the column name is the trap
from {{ ref('stg_sales_orders') }}
group by 1
