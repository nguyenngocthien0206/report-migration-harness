select
    format_year_month(recharge_date) as report_month,
    channel,
    sum(amount_vnd) as amount_vnd,
    count(*) as recharge_count
from recharges
group by format_year_month(recharge_date), channel
