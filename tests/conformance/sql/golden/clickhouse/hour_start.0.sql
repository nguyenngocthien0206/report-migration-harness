SELECT
  CAST(toStartOfHour(CAST('2026-05-31 17:59:59' AS DateTime64(6, 'UTC'))) AS DateTime64(6, 'UTC')) AS result
