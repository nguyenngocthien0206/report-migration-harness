SELECT
  CAST(toStartOfHour(CAST('2026-01-01 00:30:00' AS DateTime64(6, 'UTC'))) AS DateTime64(6, 'UTC')) AS result
