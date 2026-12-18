SELECT
  SUM(x) AS result
FROM (VALUES
  (CAST('1.5' AS DECIMAL(2, 1))),
  (CAST('2.25' AS DECIMAL(3, 2)))) AS t(x)
