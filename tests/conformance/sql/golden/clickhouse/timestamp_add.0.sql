SELECT
  addDays(CAST(CAST('2026-03-05 10:20:30' AS DateTime64(6, 'UTC')) AS DateTime64(6, 'UTC')), -7) AS result
