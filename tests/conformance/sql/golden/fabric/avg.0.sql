SELECT
  AVG(CAST(x AS FLOAT)) AS result
FROM (VALUES
  (1),
  (2),
  (NULL)) AS t(x)
