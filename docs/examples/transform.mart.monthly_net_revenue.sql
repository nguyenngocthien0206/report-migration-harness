-- Canonical SQL. Rules from analysis: VAT /1.1, round after sum, pending included,
-- cancelled and soft-deleted excluded, month from local order date.
select
    format_year_month(order_date) as report_month,
    region_code as region,
    round(sum(gross_amount / 1.1), 0) as net_revenue,
    count(*) as order_count
from orders
where order_status <> 'cancelled'
  and not is_deleted
group by format_year_month(order_date), region_code
