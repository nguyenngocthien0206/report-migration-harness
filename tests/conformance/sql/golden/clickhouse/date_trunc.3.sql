SELECT
  CAST(dateTrunc('QUARTER', CAST(CAST('2026-05-15 23:00:00' AS DateTime64(6, 'UTC')) AS Date32)) AS Date32) AS result
