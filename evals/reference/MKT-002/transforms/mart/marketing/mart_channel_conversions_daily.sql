select
    conversion_date,
    channel,
    count(order_id) as order_count,
    round(sum(revenue), 2) as revenue
from order_channels
group by conversion_date, channel
