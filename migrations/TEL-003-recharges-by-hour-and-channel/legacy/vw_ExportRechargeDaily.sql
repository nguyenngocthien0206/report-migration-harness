-- Synthetic legacy export view (demo). Source of "Nap tien theo kenh.xlsx".
-- The name says daily, but rows are per hour: the gateway writes UTC and the workbook
-- needs the hours to build local days.
CREATE VIEW dbo.vw_ExportRechargeDaily
AS
SELECT
    CAST(DATEADD(hour, DATEDIFF(hour, 0, r.RechargedAtUtc), 0) AS datetime2(0)) AS RechargeHourUtc,
    -- source codes that nobody has mapped yet
    ISNULL(c.ChannelName, 'OTHER')          AS Channel,
    COUNT(*)                                AS RechargeCount,
    CAST(SUM(r.AmountVND) AS decimal(38,2)) AS AmountVND
FROM dbo.Recharge AS r WITH (NOLOCK)
LEFT JOIN dbo.RechargeChannel AS c WITH (NOLOCK) ON c.SourceCode = r.SourceCode
GROUP BY
    CAST(DATEADD(hour, DATEDIFF(hour, 0, r.RechargedAtUtc), 0) AS datetime2(0)),
    ISNULL(c.ChannelName, 'OTHER');
