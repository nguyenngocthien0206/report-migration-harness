-- Synthetic legacy export procedure (demo). One-off customer list for the 2019 loyalty mailing.
-- Counts the orders of every customer, region by region.
CREATE PROCEDURE dbo.usp_ExportCustomerList_2019
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Region char(3), @sql nvarchar(max);

    CREATE TABLE #List
    (
        RegionCode   char(3),
        CustomerID   int,
        CustomerName nvarchar(100),
        Email        varchar(200),
        OrderCount   int
    );

    DECLARE curRegion CURSOR LOCAL FAST_FORWARD FOR
        SELECT DISTINCT RegionCode FROM dbo.Store ORDER BY RegionCode;

    OPEN curRegion;
    FETCH NEXT FROM curRegion INTO @Region;

    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @sql = N'INSERT INTO #List (RegionCode, CustomerID, CustomerName, Email, OrderCount)
            SELECT o.RegionCode, c.CustomerID, c.CustomerName, c.Email, COUNT(*)
            FROM dbo.Customer c
            JOIN dbo.SalesOrder o ON o.CustomerID = c.CustomerID
            WHERE o.OrderDate >= ''20190101''
              AND o.RegionCode = ''' + REPLACE(@Region, '''', '''''') + N'''
            GROUP BY o.RegionCode, c.CustomerID, c.CustomerName, c.Email';
        EXEC (@sql);

        FETCH NEXT FROM curRegion INTO @Region;
    END;

    CLOSE curRegion;
    DEALLOCATE curRegion;

    SELECT RegionCode, CustomerID, CustomerName, Email, OrderCount
    FROM #List
    ORDER BY RegionCode, CustomerID;
END;
