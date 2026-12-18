/* Synthetic legacy export procedure (demo).
   Inventory turnover per store for one quarter, pasted into "Vong quay ton kho.xlsm".

   exec dbo.usp_ExportInventoryTurnover '2026Q2'

   All stores are returned. StoreStatus tells the workbook which ones are closed. */
CREATE PROCEDURE dbo.usp_ExportInventoryTurnover
    @Quarter char(6)
AS
SET NOCOUNT ON;

DECLARE @QuarterStart date, @NextQuarter date, @OpeningDay date, @ClosingDay date;

SELECT @QuarterStart = dbo.fn_QuarterStart(@Quarter);
SELECT @NextQuarter  = DATEADD(month, 3, @QuarterStart);
SELECT @OpeningDay   = DATEADD(day, -1, @QuarterStart),    -- snapshot before the quarter opens
       @ClosingDay   = DATEADD(day, -1, @NextQuarter);     -- last day of the quarter

-- cost of goods sold at current product cost; returns are not deducted
SELECT  l.StoreID,
        CAST(SUM(l.Quantity * p.UnitCostVND) AS decimal(19,2)) AS CogsVND
INTO    #Cogs
FROM    dbo.SalesOrder o (NOLOCK)
        JOIN dbo.SalesOrderLine l (NOLOCK) ON l.OrderID = o.OrderID
        JOIN dbo.Product p (NOLOCK) ON p.ProductID = l.ProductID
WHERE   o.OrderDate >= @QuarterStart
        AND o.OrderDate < @NextQuarter
        AND o.Status <> 'C'
        AND o.IsDeleted = 0
GROUP BY l.StoreID;

-- average of opening and closing stock; a missing snapshot counts as zero stock
SELECT  i.StoreID,
        CAST(SUM(i.QuantityOnHand * i.UnitCostVND) / 2.0 AS decimal(19,3)) AS AvgInventoryVND
INTO    #Inventory
FROM    dbo.InventorySnapshot i (NOLOCK)
WHERE   i.SnapshotDate IN (@OpeningDay, @ClosingDay)
GROUP BY i.StoreID;

SELECT  s.StoreCode,
        s.StoreName,
        CAST(CASE WHEN s.ClosedDate <= @ClosingDay THEN 'CLOSED' ELSE 'OPEN' END AS varchar(6)) AS StoreStatus,
        CAST(ISNULL(c.CogsVND, 0) AS decimal(38,2))         AS CogsVND,
        CAST(ISNULL(i.AvgInventoryVND, 0) AS decimal(38,2)) AS AvgInventoryVND,
        CAST(ISNULL(c.CogsVND, 0) / NULLIF(i.AvgInventoryVND, 0) AS decimal(18,4)) AS Turnover
FROM    dbo.Store s (NOLOCK)
        LEFT JOIN #Cogs c ON c.StoreID = s.StoreID
        LEFT JOIN #Inventory i ON i.StoreID = s.StoreID
ORDER BY s.StoreCode;
