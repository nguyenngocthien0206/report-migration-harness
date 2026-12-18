/* Canonical SQL. Rules from analysis: VAT /1.1, round after sum, pending included, */
/* cancelled and soft-deleted excluded, month in the business timezone. */
SELECT
  DATE_FORMAT(CONVERT_TIMEZONE('UTC', 'Asia/Ho_Chi_Minh', ordered_at), 'yyyy-MM') AS report_month,
  region_code AS region,
  ROUND(SUM(CAST(gross_amount AS DOUBLE) / 1.1), 0) AS net_revenue,
  COUNT(*) AS order_count
FROM orders
WHERE
  order_status <> 'cancelled' AND NOT is_deleted
GROUP BY
  DATE_FORMAT(CONVERT_TIMEZONE('UTC', 'Asia/Ho_Chi_Minh', ordered_at), 'yyyy-MM'),
  region_code
