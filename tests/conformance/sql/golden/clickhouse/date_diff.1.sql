SELECT
  DATE_DIFF(
    DAY,
    CAST(CAST('2026-01-31' AS Date32) AS Date32),
    CAST(CAST('2026-03-01' AS Date32) AS Date32)
  ) AS result
