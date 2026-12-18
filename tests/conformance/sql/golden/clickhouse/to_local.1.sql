SELECT
  toDateTime64(toString(CAST('2026-07-01 12:00:00' AS DateTime64(6, 'UTC')), 'Europe/Berlin'), 6, 'UTC') AS result
