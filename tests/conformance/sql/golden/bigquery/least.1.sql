SELECT
  (
    (SELECT MIN(v) FROM UNNEST(['b', 'a']) AS v)
  ) AS result
