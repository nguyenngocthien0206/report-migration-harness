-- Left joins keep every line. A line without its order, product or store breaks the required
-- columns of the contract, so it is found and not lost.
select
    l.order_id,
    l.line_number,
    o.order_date,
    p.product_code,
    p.category_code,
    s.store_code,
    s.closed_date as store_closed_date,
    l.quantity,
    l.line_amount,
    p.unit_cost,
    o.order_status,
    o.is_deleted
from lines as l
left join orders as o on l.order_id = o.order_id
left join products as p on l.product_id = p.product_id
left join stores as s on l.store_id = s.store_id
