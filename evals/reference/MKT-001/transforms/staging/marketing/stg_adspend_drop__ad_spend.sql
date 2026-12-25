select
    spend_date,
    campaign_code,
    cast(spend_usd as number(18, 2)) as spend_usd,
    impressions,
    clicks
from ad_spend
