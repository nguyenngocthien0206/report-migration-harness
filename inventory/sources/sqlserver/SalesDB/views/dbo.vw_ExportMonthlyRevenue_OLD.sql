-- Synthetic legacy export view (demo). First version of the monthly revenue export.
-- Replaced by dbo.vw_ExportMonthlyRevenue. Keep until accounting confirms nobody opens it.
CREATE VIEW dbo.vw_ExportMonthlyRevenue_OLD
AS
SELECT
    YEAR(o.OrderDate)       AS ReportYear,
    MONTH(o.OrderDate)      AS ReportMonthNo,
    o.RegionCode            AS Region,
    SUM(l.LineAmountVND)    AS GrossRevenue
FROM dbo.SalesOrder o, dbo.SalesOrderLine l
WHERE o.OrderID = l.OrderID
  AND o.Status = 'F'
GROUP BY YEAR(o.OrderDate), MONTH(o.OrderDate), o.RegionCode;
