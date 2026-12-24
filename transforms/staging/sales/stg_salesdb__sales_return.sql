select
    return_id,
    order_id,
    line_number,
    -- defaultTimezone of the landing column
    to_utc(return_date, 'Asia/Ho_Chi_Minh') as returned_at,
    cast(return_date as date) as return_date,
    quantity,
    cast(refund_amount_vnd as number(18, 2)) as refund_amount
from sales_return
