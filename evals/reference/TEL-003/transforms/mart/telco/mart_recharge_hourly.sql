-- The hour is UTC, as in the legacy view. The business date is the one in Vietnam, which the
-- workbook worked out with + 7 hours.
select
    hour_start(recharged_at) as recharge_hour_at,
    recharge_date,
    channel,
    count(*) as recharge_count,
    sum(amount) as recharge_amount
from recharge_channels
group by hour_start(recharged_at), recharge_date, channel
