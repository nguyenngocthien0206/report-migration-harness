SELECT
  LOWER(
    HEX(
      SHA256(
        CONCAT(COALESCE(CAST(NULL AS String), '\\N'), '|', COALESCE(CAST('HN' AS String), '\\N'))
      )
    )
  ) AS result
