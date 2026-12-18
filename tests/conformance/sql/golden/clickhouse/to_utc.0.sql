SELECT
  toTimeZone(toDateTime64(toString(CAST('2026-02-01 01:30:00' AS DateTime64(6, 'UTC'))), 6, 'Asia/Ho_Chi_Minh'), 'UTC') AS result
