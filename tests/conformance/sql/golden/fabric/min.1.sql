SELECT
  MIN(x) AS result
FROM (VALUES
  ('b'),
  ('a')) AS t(x)
