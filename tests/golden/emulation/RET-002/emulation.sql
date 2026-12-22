-- Reviewed emulation of SalesDB.dbo.usp_ExportTopProducts for the oracle (SPEC 6.6, LGC-001).
-- One SELECT with the meaning of the procedure: the temp tables #Sales and #Returns are the
-- CTEs Sales and Returned, and the variable @ToExclusive is written where it is used.
-- Parameters: @FromDate date, @ToDate date, @TopN int.
WITH Sales AS
(
    SELECT
        l.ProductID,
        SUM(l.Quantity)         AS Qty,
        SUM(l.LineAmountVND)    AS Amount
    FROM dbo.SalesOrder o WITH (NOLOCK)
    INNER JOIN dbo.SalesOrderLine l WITH (NOLOCK) ON l.OrderID = o.OrderID
    WHERE o.OrderDate >= @FromDate
      AND o.OrderDate < CAST(DATEADD(day, 1, @ToDate) AS datetime)
      AND o.Status <> 'C'
      AND o.IsDeleted = 0
    GROUP BY l.ProductID
),
Returned AS
(
    -- returns are booked on the day the goods come back, the order itself can be older
    SELECT
        l.ProductID,
        SUM(r.Quantity)         AS Qty,
        SUM(r.RefundAmountVND)  AS Amount
    FROM dbo.SalesReturn r WITH (NOLOCK)
    INNER JOIN dbo.SalesOrderLine l WITH (NOLOCK)
            ON l.OrderID = r.OrderID AND l.LineNumber = r.LineNumber
    INNER JOIN dbo.SalesOrder o WITH (NOLOCK) ON o.OrderID = r.OrderID
    WHERE r.ReturnDate >= @FromDate
      AND r.ReturnDate < CAST(DATEADD(day, 1, @ToDate) AS datetime)
      AND o.Status <> 'C'
      AND o.IsDeleted = 0
    GROUP BY l.ProductID
)
SELECT TOP (@TopN)
    CAST(ROW_NUMBER() OVER (ORDER BY n.RevenueNetVND DESC, p.ProductCode) AS int) AS RankNo,
    p.ProductCode,
    p.ProductName,
    p.CategoryCode,
    n.QuantityNet,
    n.RevenueNetVND
FROM (
    SELECT
        ISNULL(s.ProductID, r.ProductID)                                 AS ProductID,
        ISNULL(s.Qty, 0) - ISNULL(r.Qty, 0)                              AS QuantityNet,
        CAST(ISNULL(s.Amount, 0) - ISNULL(r.Amount, 0) AS decimal(38,2)) AS RevenueNetVND
    FROM Sales s
    FULL OUTER JOIN Returned r ON r.ProductID = s.ProductID
) n
INNER JOIN dbo.Product p WITH (NOLOCK) ON p.ProductID = n.ProductID
ORDER BY RankNo;
