SELECT
  AVG(x) AS result
FROM (VALUES
  (1),
  (2),
  (NULL)) AS t(x)
