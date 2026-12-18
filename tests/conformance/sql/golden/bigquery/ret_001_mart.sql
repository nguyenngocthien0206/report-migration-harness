/* Canonical SQL. Rules from analysis: VAT /1.1, round after sum, pending included, */
/* cancelled and soft-deleted excluded, month in the business timezone. */
SELECT
  FORMAT_DATETIME('%Y-%m', DATETIME(TIMESTAMP(ordered_at), 'Asia/Ho_Chi_Minh')) AS report_month,
  region_code AS region,
  ROUND(SUM(CAST(gross_amount AS FLOAT64) / 1.1), 0) AS net_revenue,
  COUNT(*) AS order_count
FROM orders
WHERE
  order_status <> 'cancelled' AND NOT is_deleted
GROUP BY
  FORMAT_DATETIME('%Y-%m', DATETIME(TIMESTAMP(ordered_at), 'Asia/Ho_Chi_Minh')),
  region_code
