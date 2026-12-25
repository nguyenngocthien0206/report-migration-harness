-- One row of usage is one active subscriber on one day. The average divides by every calendar day
-- of the month, as the legacy view does.
with usage_of_month as (
    select
        date_trunc('month', usage_date) as month_start_date,
        msisdn_prefix,
        sum(charge_amount) as revenue,
        count(*) as active_subscriber_days
    from usage_days
    where not is_test_sim
    group by date_trunc('month', usage_date), msisdn_prefix
),

months as (
    select
        month_start_date,
        msisdn_prefix,
        revenue,
        active_subscriber_days,
        date_diff('day', month_start_date, date_add('month', 1, month_start_date)) as days_in_month
    from usage_of_month
)

select
    format_year_month(month_start_date) as report_month,
    msisdn_prefix,
    revenue,
    -- the unit of the workbook
    revenue * 0.001 as revenue_thousand_vnd,
    active_subscriber_days,
    round(
        safe_divide(active_subscriber_days, days_in_month), 4
    ) as average_daily_active_subscribers,
    round(safe_divide(revenue * days_in_month, active_subscriber_days), 2) as arpu
from months
