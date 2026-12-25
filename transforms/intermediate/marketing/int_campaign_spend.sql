-- A left join on purpose, so that money spent on a campaign that nobody knows stays.
select
    s.spend_date,
    s.campaign_code,
    k.status as campaign_status,
    s.spend_usd,
    s.impressions,
    s.clicks
from ad_spend as s
left join campaigns as k on s.campaign_code = k.campaign_code
