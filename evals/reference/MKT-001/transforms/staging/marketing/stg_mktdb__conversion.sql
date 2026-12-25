-- The server writes local time. The touchpoints are in UTC, so the order gets UTC as well.
select
    conversion_id,
    order_id,
    visitor_id,
    to_utc(converted_at, 'Asia/Ho_Chi_Minh') as converted_at,
    cast(converted_at as date) as conversion_date,
    cast(revenue_vnd as number(18, 2)) as revenue
from conversion
