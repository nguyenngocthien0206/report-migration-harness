SELECT
  DENSE_RANK() OVER (ORDER BY x) AS result
FROM (VALUES
  (1, 10),
  (2, 20),
  (3, 10)) AS t(n, x)
ORDER BY
  n
