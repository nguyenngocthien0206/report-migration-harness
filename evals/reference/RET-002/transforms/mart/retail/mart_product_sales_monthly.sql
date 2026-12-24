-- A product can have returns in a month without any sale, so both sides are added up as movements.
with movements as (
    select
        order_date as movement_date,
        product_code,
        category_code,
        quantity as units_sold,
        line_amount as sold_amount,
        0 as units_returned,
        cast(0 as number(18, 2)) as refund_amount
    from order_lines
    where order_status <> 'cancelled'
        and not is_deleted
    union all
    select
        return_date as movement_date,
        product_code,
        category_code,
        0 as units_sold,
        cast(0 as number(18, 2)) as sold_amount,
        quantity as units_returned,
        refund_amount
    from returns
    where order_status <> 'cancelled'
        and not is_deleted
)

select
    date_trunc('month', movement_date) as sales_month_date,
    product_code,
    category_code,
    sum(units_sold) as units_sold,
    round(sum(sold_amount), 2) as gross_merchandise_value,
    sum(units_returned) as units_returned,
    round(sum(refund_amount), 2) as refund_amount
from movements
group by date_trunc('month', movement_date), product_code, category_code
