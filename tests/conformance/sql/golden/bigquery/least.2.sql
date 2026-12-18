SELECT
  (
    (SELECT MIN(v) FROM UNNEST([NULL, NULL]) AS v)
  ) AS result
