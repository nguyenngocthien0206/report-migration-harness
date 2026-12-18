-- Synthetic legacy export view (demo). Users ran:  SELECT * FROM dbo.vw_ExportMonthlyRevenue
-- and pasted the result into "Doanh thu theo thang.xlsx". Rounding happens in Excel, not here.
CREATE VIEW dbo.vw_ExportMonthlyRevenue
AS
SELECT
    CONVERT(char(7), o.OrderDate, 120)      AS ReportMonth,
    RTRIM(o.RegionCode)                     AS Region,
    SUM(o.AmountVND / 1.1)                  AS NetRevenueRaw,
    COUNT(*)                                AS OrderCount
FROM dbo.SalesOrder AS o WITH (NOLOCK)
WHERE o.Status <> 'C'
  AND o.IsDeleted = 0
GROUP BY CONVERT(char(7), o.OrderDate, 120), RTRIM(o.RegionCode);
