select
    order_id,
    line_number,
    product_id,
    store_id,
    quantity,
    cast(line_amount_vnd as number(18, 2)) as line_amount
from sales_order_line
