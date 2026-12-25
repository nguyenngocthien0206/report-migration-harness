-- The base is who was active at the end of the first day. Lost is who of them is not active any
-- more at the end of the last day: the number moved, or 90 days without a recharge.
with counted as (
    select
        date_add('day', -1, date_add('month', 1, month_start_date)) as month_end_date,
        subscription_type,
        sum(case when is_active_at_start then 1 else 0 end) as opening_active_subscribers,
        sum(
            case when is_active_at_start and not is_active_at_end then 1 else 0 end
        ) as churned_subscribers
    from subscriber_months
    group by month_start_date, subscription_type
)

select
    month_end_date,
    subscription_type,
    opening_active_subscribers,
    churned_subscribers,
    round(safe_divide(churned_subscribers, opening_active_subscribers), 4) as churn_rate
from counted
