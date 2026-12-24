-- A left join keeps every return. One without its order line breaks the required columns.
select
    r.return_id,
    r.order_id,
    r.line_number,
    r.return_date,
    l.product_code,
    l.category_code,
    l.store_code,
    r.quantity,
    r.refund_amount,
    l.order_status,
    l.is_deleted
from sales_returns as r
left join order_lines as l
    on r.order_id = l.order_id
        and r.line_number = l.line_number
