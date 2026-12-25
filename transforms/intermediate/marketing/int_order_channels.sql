-- A direct visit only counts when the visitor came through no other channel in the 30 days.
select
    order_id,
    conversion_date,
    case
        when last_channel_touch_at >= timestamp_add('day', -30, converted_at) then last_channel
        when last_direct_touch_at >= timestamp_add('day', -30, converted_at) then 'DIRECT'
        else 'UNKNOWN'
    end as channel,
    revenue
from orders
