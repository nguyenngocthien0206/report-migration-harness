SELECT
  LOWER(
    HEX(
      SHA256(
        CONCAT(COALESCE(CAST(1 AS String), '\\N'), '|', COALESCE(CAST('HN' AS String), '\\N'))
      )
    )
  ) AS result
