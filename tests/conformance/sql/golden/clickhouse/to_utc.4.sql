SELECT
  toTimeZone(toDateTime64(toString(NULL), 6, 'Asia/Ho_Chi_Minh'), 'UTC') AS result
