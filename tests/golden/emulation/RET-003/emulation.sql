-- Reviewed emulation of SalesDB.dbo.usp_ExportInventoryTurnover for the oracle (SPEC 6.6, LGC-001).
-- One SELECT with the meaning of the procedure: the temp tables #Cogs and #Inventory are CTEs,
-- the variables are the columns of the CTE Days, and dbo.fn_QuarterStart is written out.
-- Parameter: @Quarter char(6), such as 2026Q2.
WITH QuarterStart AS
(
    -- dbo.fn_QuarterStart(@Quarter)
    SELECT DATEFROMPARTS(
        CAST(SUBSTRING(@Quarter, 1, 4) AS int),
        (CAST(SUBSTRING(@Quarter, 6, 1) AS int) - 1) * 3 + 1,
        1) AS QuarterStart
),
Days AS
(
    SELECT
        q.QuarterStart,
        DATEADD(month, 3, q.QuarterStart)                    AS NextQuarter,
        DATEADD(day, -1, q.QuarterStart)                     AS OpeningDay,  -- snapshot before the quarter opens
        DATEADD(day, -1, DATEADD(month, 3, q.QuarterStart))  AS ClosingDay   -- last day of the quarter
    FROM QuarterStart q
),
Cogs AS
(
    -- cost of goods sold at current product cost; returns are not deducted
    SELECT  l.StoreID,
            CAST(SUM(l.Quantity * p.UnitCostVND) AS decimal(19,2)) AS CogsVND
    FROM    dbo.SalesOrder o (NOLOCK)
            JOIN dbo.SalesOrderLine l (NOLOCK) ON l.OrderID = o.OrderID
            JOIN dbo.Product p (NOLOCK) ON p.ProductID = l.ProductID
            CROSS JOIN Days d
    WHERE   o.OrderDate >= d.QuarterStart
            AND o.OrderDate < d.NextQuarter
            AND o.Status <> 'C'
            AND o.IsDeleted = 0
    GROUP BY l.StoreID
),
Inventory AS
(
    -- average of opening and closing stock; a missing snapshot counts as zero stock
    SELECT  i.StoreID,
            CAST(SUM(i.QuantityOnHand * i.UnitCostVND) / 2.0 AS decimal(19,3)) AS AvgInventoryVND
    FROM    dbo.InventorySnapshot i (NOLOCK)
            CROSS JOIN Days d
    WHERE   i.SnapshotDate IN (d.OpeningDay, d.ClosingDay)
    GROUP BY i.StoreID
)
SELECT  s.StoreCode,
        s.StoreName,
        CAST(CASE WHEN s.ClosedDate <= d.ClosingDay THEN 'CLOSED' ELSE 'OPEN' END AS varchar(6)) AS StoreStatus,
        CAST(ISNULL(c.CogsVND, 0) AS decimal(38,2))         AS CogsVND,
        CAST(ISNULL(i.AvgInventoryVND, 0) AS decimal(38,2)) AS AvgInventoryVND,
        CAST(ISNULL(c.CogsVND, 0) / NULLIF(i.AvgInventoryVND, 0) AS decimal(18,4)) AS Turnover
FROM    dbo.Store s (NOLOCK)
        CROSS JOIN Days d
        LEFT JOIN Cogs c ON c.StoreID = s.StoreID
        LEFT JOIN Inventory i ON i.StoreID = s.StoreID
ORDER BY s.StoreCode;
