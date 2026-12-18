SELECT
  ROW_NUMBER() OVER (ORDER BY x) AS result
FROM (VALUES
  (1, 30),
  (2, 10),
  (3, 20)) AS t(n, x)
ORDER BY
  n
