-- The count on the last day of a quarter closes that quarter and opens the next one, so it gives a
-- row to both. The other month ends are not used.
with both_ends as (
    select
        date_add('day', 1, count_date) as quarter_start_date,
        store_id,
        product_id,
        quantity_on_hand as opening_quantity,
        unit_cost as opening_unit_cost,
        0 as closing_quantity,
        cast(0 as number(18, 2)) as closing_unit_cost
    from stock_counts
    where date_add('day', 1, count_date) = date_trunc('quarter', date_add('day', 1, count_date))
    union all
    select
        date_trunc('quarter', count_date) as quarter_start_date,
        store_id,
        product_id,
        0 as opening_quantity,
        cast(0 as number(18, 2)) as opening_unit_cost,
        quantity_on_hand as closing_quantity,
        unit_cost as closing_unit_cost
    from stock_counts
    where date_add('day', 1, count_date) = date_add('month', 3, date_trunc('quarter', count_date))
)

select
    b.quarter_start_date,
    s.store_code,
    p.product_code,
    s.closed_date as store_closed_date,
    sum(b.opening_quantity) as opening_quantity,
    sum(b.opening_unit_cost) as opening_unit_cost,
    sum(b.closing_quantity) as closing_quantity,
    sum(b.closing_unit_cost) as closing_unit_cost
from both_ends as b
left join products as p on b.product_id = p.product_id
left join stores as s on b.store_id = s.store_id
group by b.quarter_start_date, s.store_code, p.product_code, s.closed_date
