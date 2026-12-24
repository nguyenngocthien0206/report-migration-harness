-- Canonical SQL (SPEC 7). Inputs are referenced by alias only; renderers map aliases to relations.
select
    order_id,
    to_utc(order_date, 'Asia/Ho_Chi_Minh') as ordered_at,  -- defaultTimezone of the landing column
    cast(order_date as date) as order_date,
    trim(region_code) as region_code,
    customer_id,
    cast(amount_vnd as number(18, 2)) as gross_amount,
    case status
        when 'F' then 'fulfilled'
        when 'P' then 'pending'
        when 'C' then 'cancelled'
    end as order_status,
    is_deleted
from sales_order
