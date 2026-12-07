-- One row per order, in the currency it was placed in (USD or CAD).
-- Episode 5's data: the same orders feed both revenue numbers.

select
    order_id,
    cast(ordered_at as timestamp)  as ordered_at,
    cast(ordered_at as date)       as order_date,
    cast(amount as decimal(18, 2)) as amount,
    currency
from {{ ref('raw_sales_orders') }}
