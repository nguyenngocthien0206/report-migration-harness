SELECT
  LEAD(x, 1) OVER (ORDER BY x) AS result
FROM (VALUES
  (1, 10),
  (2, 20),
  (3, 30)) AS t(n, x)
ORDER BY
  n
