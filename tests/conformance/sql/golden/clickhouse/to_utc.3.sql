SELECT
  toTimeZone(toDateTime64(toString(CAST('2026-10-25 02:30:00' AS DateTime64(6, 'UTC'))), 6, 'Europe/Berlin'), 'UTC') AS result
