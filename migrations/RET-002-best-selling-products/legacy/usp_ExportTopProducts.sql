-- Synthetic legacy export procedure (demo). Best sellers of a period, for "Top san pham.xlsx".
--   EXEC dbo.usp_ExportTopProducts @FromDate = '2026-04-01', @ToDate = '2026-06-30', @TopN = 20
-- Change log
--   v1  first version, sales only
--   v2  returns deducted, on request of the category managers
--   v3  fixed order for products with equal revenue (the list changed on every refresh)
CREATE PROCEDURE dbo.usp_ExportTopProducts
    @FromDate date,
    @ToDate   date,
    @TopN     int
AS
BEGIN
    SET NOCOUNT ON;

    -- OrderDate and ReturnDate have a time part: compare with the day after @ToDate
    DECLARE @ToExclusive datetime;
    SET @ToExclusive = DATEADD(day, 1, @ToDate);

    IF OBJECT_ID('tempdb..#Sales') IS NOT NULL DROP TABLE #Sales;
    IF OBJECT_ID('tempdb..#Returns') IS NOT NULL DROP TABLE #Returns;

    SELECT
        l.ProductID,
        SUM(l.Quantity)         AS Qty,
        SUM(l.LineAmountVND)    AS Amount
    INTO #Sales
    FROM dbo.SalesOrder o WITH (NOLOCK)
    INNER JOIN dbo.SalesOrderLine l WITH (NOLOCK) ON l.OrderID = o.OrderID
    WHERE o.OrderDate >= @FromDate
      AND o.OrderDate < @ToExclusive
      AND o.Status <> 'C'
      AND o.IsDeleted = 0
    GROUP BY l.ProductID;

    -- returns are booked on the day the goods come back, the order itself can be older
    SELECT
        l.ProductID,
        SUM(r.Quantity)         AS Qty,
        SUM(r.RefundAmountVND)  AS Amount
    INTO #Returns
    FROM dbo.SalesReturn r WITH (NOLOCK)
    INNER JOIN dbo.SalesOrderLine l WITH (NOLOCK)
            ON l.OrderID = r.OrderID AND l.LineNumber = r.LineNumber
    INNER JOIN dbo.SalesOrder o WITH (NOLOCK) ON o.OrderID = r.OrderID
    WHERE r.ReturnDate >= @FromDate
      AND r.ReturnDate < @ToExclusive
      AND o.Status <> 'C'
      AND o.IsDeleted = 0
    GROUP BY l.ProductID;

    SELECT TOP (@TopN)
        -- equal revenue: lowest product code first
        CAST(ROW_NUMBER() OVER (ORDER BY n.RevenueNetVND DESC, p.ProductCode) AS int) AS RankNo,
        p.ProductCode,
        p.ProductName,
        p.CategoryCode,
        n.QuantityNet,
        n.RevenueNetVND
    FROM (
        -- full join: a product can have returns in the period without any sale
        SELECT
            ISNULL(s.ProductID, r.ProductID)                                AS ProductID,
            ISNULL(s.Qty, 0) - ISNULL(r.Qty, 0)                             AS QuantityNet,
            CAST(ISNULL(s.Amount, 0) - ISNULL(r.Amount, 0) AS decimal(38,2)) AS RevenueNetVND
        FROM #Sales s
        FULL OUTER JOIN #Returns r ON r.ProductID = s.ProductID
    ) n
    INNER JOIN dbo.Product p WITH (NOLOCK) ON p.ProductID = n.ProductID
    ORDER BY RankNo;

    DROP TABLE #Sales;
    DROP TABLE #Returns;
END;
