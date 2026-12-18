-- Synthetic legacy export view (demo). Source of "Chuyen doi theo kenh.xlsm".
-- One row per row of dbo.Conversion. Orders sent twice by the web shop are cleaned in the workbook.
CREATE VIEW dbo.vw_ExportTouchpointConversions
AS
SELECT
    c.OrderID,
    CAST(c.ConvertedAt AS date)         AS ConversionDate,
    ISNULL(t.ChannelCode, 'UNKNOWN')    AS Channel,
    c.RevenueVND
FROM dbo.Conversion AS c WITH (NOLOCK)
OUTER APPLY (
    SELECT TOP (1) tp.ChannelCode
    FROM dbo.Touchpoint AS tp WITH (NOLOCK)
    WHERE tp.VisitorID = c.VisitorID
      AND tp.TouchedAt <= c.ConvertedAt
      AND tp.TouchedAt >= DATEADD(day, -30, c.ConvertedAt)
    ORDER BY
        -- a direct visit only wins when there is nothing else
        CASE WHEN tp.ChannelCode = 'DIRECT' THEN 1 ELSE 0 END,
        tp.TouchedAt DESC,
        tp.TouchpointID DESC
) AS t;
