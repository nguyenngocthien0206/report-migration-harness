-- The last touches are kept however old they are. Each report has its own lookback, 7 or 30 days,
-- and applies it later. The visitor is needed for the join only and stays behind.
with orders as (
    select
        order_id,
        visitor_id,
        converted_at,
        conversion_date,
        revenue,
        -- the web shop can send an order twice: the first record counts
        row_number() over (partition by order_id order by conversion_id) as message_number
    from conversions
),

touches as (
    select
        o.order_id,
        t.channel,
        t.touched_at,
        t.campaign_id is not null as has_campaign,
        t.channel = 'DIRECT' as is_direct,
        -- a campaign that nobody knows must not lose its order
        coalesce(k.campaign_code, 'UNKNOWN') as campaign_code,
        row_number() over (
            partition by o.order_id, t.campaign_id is not null
            order by t.touched_at desc, t.touchpoint_id desc
        ) as campaign_rank,
        row_number() over (
            partition by o.order_id, t.channel = 'DIRECT'
            order by t.touched_at desc, t.touchpoint_id desc
        ) as channel_rank
    from orders as o
    inner join touchpoints as t
        on o.visitor_id = t.visitor_id
            and o.converted_at >= t.touched_at
    left join campaigns as k on t.campaign_id = k.campaign_id
    where o.message_number = 1
),

last_touches as (
    select
        order_id,
        max(case when has_campaign and campaign_rank = 1 then campaign_code end)
            as last_campaign_code,
        max(case when has_campaign and campaign_rank = 1 then touched_at end)
            as last_campaign_touch_at,
        max(case when not is_direct and channel_rank = 1 then channel end) as last_channel,
        max(case when not is_direct and channel_rank = 1 then touched_at end)
            as last_channel_touch_at,
        max(case when is_direct and channel_rank = 1 then touched_at end) as last_direct_touch_at
    from touches
    group by order_id
)

select
    o.order_id,
    o.converted_at,
    o.conversion_date,
    o.revenue,
    l.last_campaign_code,
    l.last_campaign_touch_at,
    l.last_channel,
    l.last_channel_touch_at,
    l.last_direct_touch_at
from orders as o
left join last_touches as l on o.order_id = l.order_id
where o.message_number = 1
