SELECT
  MIN(x) AS result
FROM (
  SELECT
    'b' AS x
  UNION ALL
  SELECT
    'a'
) AS t
