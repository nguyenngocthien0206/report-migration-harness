-- Canonical SQL. Rules from the analysis: sales count on the order date and returns on the return
-- date, pending orders count, cancelled and deleted ones do not, equal revenue goes to the lower
-- product code, and gifts are hidden after ranking, so they leave gaps in the ranks.
with movements as (
    select
        order_date as movement_date,
        product_code,
        quantity,
        line_amount as amount
    from order_lines
    where order_status <> 'cancelled'
        and not is_deleted
    union all
    select
        return_date as movement_date,
        product_code,
        -quantity as quantity,
        -refund_amount as amount
    from returns
    where order_status <> 'cancelled'
        and not is_deleted
),

by_period as (
    select
        'month' as period_type,
        date_trunc('month', movement_date) as period_start_date,
        date_add('month', 1, date_trunc('month', movement_date)) as next_start_date,
        product_code,
        quantity,
        amount
    from movements
    union all
    select
        'quarter' as period_type,
        date_trunc('quarter', movement_date) as period_start_date,
        date_add('month', 3, date_trunc('quarter', movement_date)) as next_start_date,
        product_code,
        quantity,
        amount
    from movements
),

totals as (
    select
        period_type,
        period_start_date,
        next_start_date,
        product_code,
        sum(quantity) as quantity_net,
        sum(amount) as revenue_net
    from by_period
    group by period_type, period_start_date, next_start_date, product_code
),

ranked as (
    select
        t.period_type,
        t.period_start_date,
        t.next_start_date,
        t.product_code,
        p.product_name,
        p.category_code,
        t.quantity_net,
        t.revenue_net,
        row_number() over (
            partition by t.period_type, t.period_start_date
            order by t.revenue_net desc, t.product_code asc
        ) as rank_number
    from totals as t
    left join products as p on t.product_code = p.product_code
)

select
    r.period_type,
    r.period_start_date,
    r.product_code,
    r.product_name,
    r.category_code,
    r.rank_number,
    r.quantity_net,
    r.revenue_net
from ranked as r
left join gift_products as g
    on r.product_code = g.product_code
        and g.gift_from_date < r.next_start_date  -- a gift on the last day of the period
        and (g.gift_to_date is null or g.gift_to_date >= date_add('day', -1, r.next_start_date))
where g.product_code is null
