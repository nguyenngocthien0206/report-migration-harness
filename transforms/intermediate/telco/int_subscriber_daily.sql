-- Replaces dbo.usp_LoadSubscriberDaily, which wrote one day per night. The legacy table starts on
-- 2026-01-01; this one starts a day earlier, so that January can be compared with the end of
-- December. The last day is the last one with a recharge: a later day would only look as if
-- everybody had stopped paying.
with digits as (
    select 0 as digit
    union all
    select 1 as digit
    union all
    select 2 as digit
    union all
    select 3 as digit
    union all
    select 4 as digit
    union all
    select 5 as digit
    union all
    select 6 as digit
    union all
    select 7 as digit
    union all
    select 8 as digit
    union all
    select 9 as digit
),

-- 10000 days, more than 27 years
days as (
    select
        date_add(
            'day',
            o.digit + 10 * t.digit + 100 * h.digit + 1000 * k.digit,
            date '2025-12-31'
        ) as snapshot_date
    from digits as o
    cross join digits as t
    cross join digits as h
    cross join digits as k
),

last_day as (
    select max(recharge_date) as last_date
    from recharges
),

left_network as (
    select
        subscriber_id,
        min(port_out_date) as port_out_date
    from port_outs
    group by subscriber_id
),

status as (
    select
        d.snapshot_date,
        s.subscriber_id,
        s.subscription_type,
        p.subscriber_id is not null as has_left
    from days as d
    inner join last_day as l on d.snapshot_date <= l.last_date
    inner join subscribers as s on d.snapshot_date >= s.activation_date
    left join left_network as p
        on s.subscriber_id = p.subscriber_id
            and d.snapshot_date >= p.port_out_date
)

select
    s.snapshot_date,
    s.subscriber_id,
    s.subscription_type,
    not s.has_left as is_active,
    max(r.recharge_date) as last_recharge_date,
    -- a number that moved to another operator counts as churn from that day on
    case when s.has_left then 'PORT_OUT' end as churn_reason
from status as s
left join recharges as r
    on s.subscriber_id = r.subscriber_id
        and s.snapshot_date >= r.recharge_date
group by s.snapshot_date, s.subscriber_id, s.subscription_type, s.has_left
