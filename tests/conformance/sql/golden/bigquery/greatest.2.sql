SELECT
  (
    (SELECT MAX(v) FROM UNNEST([NULL, NULL]) AS v)
  ) AS result
