SELECT
  addHours(CAST(CAST('2025-12-31 00:30:00' AS DateTime64(6, 'UTC')) AS DateTime64(6, 'UTC')), 25) AS result
