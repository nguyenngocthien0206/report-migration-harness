-- Canonical SQL. Rules from analysis: VAT /1.1, round after sum, pending included,
-- cancelled and soft-deleted excluded, month in the business timezone.
select
    format_year_month(to_local(ordered_at, :business_timezone)) as report_month,
    region_code as region,
    round(sum(gross_amount / 1.1), 0) as net_revenue,
    count(*) as order_count
from orders
where order_status <> 'cancelled'
    and not is_deleted
group by format_year_month(to_local(ordered_at, :business_timezone)), region_code
