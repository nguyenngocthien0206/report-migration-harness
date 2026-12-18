SELECT
  (
    (SELECT MAX(v) FROM UNNEST([1, NULL, 3]) AS v)
  ) AS result
