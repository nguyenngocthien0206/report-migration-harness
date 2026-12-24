-- Canonical SQL. Rules from the analysis: cost at the current unit cost without deducting returns,
-- stock as the mean of the counts before and at the end of the quarter, a store without sales or
-- stock still has a row, and a store closed by the last day of the quarter has none.
with cost_of_sales as (
    select
        date_trunc('quarter', order_date) as quarter_start_date,
        store_code,
        sum(quantity * unit_cost) as cost_amount
    from order_lines
    where order_status <> 'cancelled'
        and not is_deleted
    group by date_trunc('quarter', order_date), store_code
),

average_stock as (
    select
        quarter_start_date,
        store_code,
        sum(
            (opening_quantity * opening_unit_cost + closing_quantity * closing_unit_cost) * 0.5
        ) as stock_value
    from quarterly_stock
    group by quarter_start_date, store_code
),

quarters as (
    select quarter_start_date from cost_of_sales
    union distinct
    select quarter_start_date from average_stock
),

store_quarters as (
    select
        q.quarter_start_date,
        s.store_code
    from quarters as q
    cross join stores as s
    union distinct
    select
        quarter_start_date,
        store_code
    from cost_of_sales
    union distinct
    select
        quarter_start_date,
        store_code
    from average_stock
)

select
    q.quarter_start_date,
    q.store_code,
    s.store_name,
    round(coalesce(c.cost_amount, 0), 2) as cost_of_goods_sold,
    round(coalesce(a.stock_value, 0), 2) as average_inventory_value,
    round(safe_divide(coalesce(c.cost_amount, 0), a.stock_value), 4) as inventory_turnover
from store_quarters as q
left join stores as s on q.store_code = s.store_code
left join cost_of_sales as c
    on q.quarter_start_date = c.quarter_start_date
        and q.store_code = c.store_code
left join average_stock as a
    on q.quarter_start_date = a.quarter_start_date
        and q.store_code = a.store_code
where s.closed_date is null
    or s.closed_date >= date_add('month', 3, q.quarter_start_date)
