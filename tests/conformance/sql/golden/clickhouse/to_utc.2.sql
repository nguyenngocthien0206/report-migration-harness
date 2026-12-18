SELECT
  toTimeZone(toDateTime64(toString(CAST('2026-03-29 02:30:00' AS DateTime64(6, 'UTC'))), 6, 'Europe/Berlin'), 'UTC') AS result
