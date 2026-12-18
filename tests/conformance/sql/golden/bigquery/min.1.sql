SELECT
  MIN(x) AS result
FROM UNNEST([STRUCT('b' AS x), STRUCT('a' AS x)]) AS t
