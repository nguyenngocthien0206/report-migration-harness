SELECT
  toTimeZone(toDateTime64(toString(CAST('2026-07-01 14:00:00' AS DateTime64(6, 'UTC'))), 6, 'Europe/Berlin'), 'UTC') AS result
