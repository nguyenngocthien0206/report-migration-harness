with spend as (
    select
        date_trunc('month', spend_date) as month_start,
        campaign_code,
        sum(spend_usd) as spend_usd
    from ad_spend
    group by date_trunc('month', spend_date), campaign_code
),

revenue as (
    select
        date_trunc('month', conversion_date) as month_start,
        last_campaign_code as campaign_code,
        sum(revenue) as attributed_revenue
    from orders
    where last_campaign_touch_at >= timestamp_add('day', -7, converted_at)
    group by date_trunc('month', conversion_date), last_campaign_code
),

months as (
    select month_start
    from spend
    union distinct
    select date_trunc('month', conversion_date) as month_start from orders
),

-- A campaign with spend or revenue that MktDB does not know gets a row without a name, which fails
-- the contract. Its money never disappears.
campaign_months as (
    select
        m.month_start,
        k.campaign_code
    from months as m
    cross join campaigns as k
    union distinct
    select
        month_start,
        campaign_code
    from spend
    union distinct
    select
        month_start,
        campaign_code
    from revenue
),

amounts as (
    select
        cm.month_start,
        cm.campaign_code,
        k.campaign_name,
        k.status,
        coalesce(s.spend_usd, 0) as spend_usd,
        -- without a rate the spend stays empty, never in another currency
        case when s.spend_usd is null then 0 else s.spend_usd * f.rate end as spend,
        coalesce(r.attributed_revenue, 0) as attributed_revenue
    from campaign_months as cm
    left join campaigns as k on cm.campaign_code = k.campaign_code
    left join spend as s
        on cm.month_start = s.month_start
            and cm.campaign_code = s.campaign_code
    left join revenue as r
        on cm.month_start = r.month_start
            and cm.campaign_code = r.campaign_code
    left join rates as f
        on cm.month_start = f.rate_date
            and f.from_currency = 'USD'
            and f.to_currency = 'VND'
            and f.rate_type = 'FIRST_DAY'
)

select
    format_year_month(month_start) as report_month,
    campaign_code,
    campaign_name,
    status,
    spend_usd,
    round(spend, 2) as spend,
    round(attributed_revenue, 2) as attributed_revenue,
    round(safe_divide(attributed_revenue, spend), 4) as roas
from amounts
where coalesce(status, '') <> 'DRAFT'
