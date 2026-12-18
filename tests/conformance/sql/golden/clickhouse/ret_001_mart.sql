/* Canonical SQL. Rules from analysis: VAT /1.1, round after sum, pending included, */
/* cancelled and soft-deleted excluded, month in the business timezone. */
SELECT
  formatDateTime(toDateTime64(toString(ordered_at, 'Asia/Ho_Chi_Minh'), 6, 'UTC'), '%Y-%m') AS report_month,
  region_code AS region,
  round(CAST(SUM(CAST(gross_amount AS Nullable(Float64)) / 1.1) AS Decimal(38, 9)), 0) AS net_revenue,
  COUNT(*) AS order_count
FROM orders
WHERE
  order_status <> 'cancelled' AND NOT is_deleted
GROUP BY
  formatDateTime(toDateTime64(toString(ordered_at, 'Asia/Ho_Chi_Minh'), 6, 'UTC'), '%Y-%m'),
  region_code
