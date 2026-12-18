SELECT
  SUM(x) AS result
FROM (
  SELECT
    CAST('1.5' AS Decimal(2, 1)) AS x
  UNION ALL
  SELECT
    CAST('2.25' AS Decimal(3, 2))
) AS t
