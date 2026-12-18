SELECT
  lead(x, 1) OVER (ORDER BY x NULLS FIRST) AS result
FROM (
  SELECT
    1 AS n,
    10 AS x
  UNION ALL
  SELECT
    2,
    20
  UNION ALL
  SELECT
    3,
    30
) AS t
ORDER BY
  n NULLS FIRST
