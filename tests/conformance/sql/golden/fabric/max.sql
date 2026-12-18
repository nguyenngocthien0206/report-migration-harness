SELECT
  MAX(x) AS result
FROM (VALUES
  (3),
  (NULL),
  (1)) AS t(x)
