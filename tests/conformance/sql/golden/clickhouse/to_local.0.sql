SELECT
  toDateTime64(toString(CAST('2026-01-31 18:30:00' AS DateTime64(6, 'UTC')), 'Asia/Ho_Chi_Minh'), 6, 'UTC') AS result
