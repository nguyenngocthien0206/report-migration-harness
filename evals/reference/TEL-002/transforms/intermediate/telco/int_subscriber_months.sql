-- Three days of a month count: the last day of the month before, the first day and the last day. A
-- month without one of them in the daily table is not complete and gives no row.
with flags as (
    select
        snapshot_date,
        date_trunc('month', snapshot_date) as month_start_date,
        date_add(
            'day', -1, date_add('month', 1, date_trunc('month', snapshot_date))
        ) as month_end_date,
        subscriber_id,
        subscription_type,
        churn_reason,
        case
            when is_active and date_diff('day', last_recharge_date, snapshot_date) < 90 then 1
            else 0
        end as active
    from subscriber_daily
),

moments as (
    select
        date_add('day', 1, snapshot_date) as month_start_date,
        subscriber_id,
        subscription_type,
        'previous_end' as moment,
        active,
        cast(null as string) as churn_reason
    from flags
    where snapshot_date = month_end_date
    union all
    select
        month_start_date,
        subscriber_id,
        subscription_type,
        'start' as moment,
        active,
        cast(null as string) as churn_reason
    from flags
    where snapshot_date = month_start_date
    union all
    select
        month_start_date,
        subscriber_id,
        subscription_type,
        'end' as moment,
        active,
        churn_reason
    from flags
    where snapshot_date = month_end_date
),

complete_months as (
    select month_start_date
    from moments
    group by month_start_date
    having count(distinct moment) = 3
)

select
    m.month_start_date,
    m.subscriber_id,
    m.subscription_type,
    max(
        case when m.moment = 'previous_end' then m.active else 0 end
    ) = 1 as is_active_at_previous_end,
    max(case when m.moment = 'start' then m.active else 0 end) = 1 as is_active_at_start,
    max(case when m.moment = 'end' then m.active else 0 end) = 1 as is_active_at_end,
    max(m.churn_reason) as churn_reason
from moments as m
inner join complete_months as c on m.month_start_date = c.month_start_date
group by m.month_start_date, m.subscriber_id, m.subscription_type
