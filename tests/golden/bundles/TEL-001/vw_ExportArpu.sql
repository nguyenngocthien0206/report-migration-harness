-- Synthetic legacy export view (demo). Source of "ARPU.xlsx".
-- Revenue is in VND. The workbook works out ARPU from the two numbers.
CREATE VIEW dbo.vw_ExportArpu
AS
SELECT
    u.ReportMonth,
    u.MsisdnPrefix,
    CAST(SUM(u.ChargeVND) AS decimal(38,2)) AS RevenueVND,
    -- one usage row = one active subscriber on one day; divide by the calendar days of the month
    CAST(CAST(COUNT(*) AS decimal(18,4)) / u.DaysInMonth AS decimal(18,4)) AS AvgDailyActives
FROM (
    SELECT
        CONVERT(char(7), d.UsageDate, 120)  AS ReportMonth,
        DAY(EOMONTH(d.UsageDate))           AS DaysInMonth,
        CAST(LEFT(s.Msisdn, 6) AS varchar(6)) AS MsisdnPrefix,
        d.ChargeVND
    FROM dbo.UsageDaily AS d WITH (NOLOCK)
    INNER JOIN dbo.Subscriber AS s WITH (NOLOCK) ON s.SubscriberID = d.SubscriberID
) AS u
GROUP BY u.ReportMonth, u.DaysInMonth, u.MsisdnPrefix;
