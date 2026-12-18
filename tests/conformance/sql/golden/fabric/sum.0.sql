SELECT
  SUM(x) AS result
FROM (VALUES
  (1),
  (NULL),
  (3)) AS t(x)
