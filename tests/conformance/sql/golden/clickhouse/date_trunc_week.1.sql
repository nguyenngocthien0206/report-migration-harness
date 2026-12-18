SELECT
  CAST(DATE_ADD(
    DAY,
    -1,
    toMonday(CAST(DATE_ADD(DAY, 1, CAST(CAST('2026-01-03' AS Date32) AS Date32)) AS Date32))
  ) AS Date32) AS result
