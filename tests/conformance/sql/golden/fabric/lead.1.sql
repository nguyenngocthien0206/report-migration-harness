SELECT
  LEAD(x, 1, 0) OVER (ORDER BY x) AS result
FROM (VALUES
  (1, 10),
  (2, 20)) AS t(n, x)
ORDER BY
  n
