-- Synthetic legacy export procedure (demo). Spend and attributed revenue per campaign, for "ROAS.xls".
--   EXEC dbo.usp_ExportCampaignSpendRevenue '2026-06'
-- Spend stays in USD, the workbook converts it.
CREATE PROCEDURE dbo.usp_ExportCampaignSpendRevenue
    @Month char(7)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @MonthStart date, @NextMonth date;
    SET @MonthStart = CONVERT(date, @Month + '-01', 23);
    SET @NextMonth = DATEADD(month, 1, @MonthStart);

    ;WITH Spend AS
    (
        SELECT a.CampaignID, SUM(a.SpendUSD) AS SpendUSD
        FROM dbo.AdSpendDaily a WITH (NOLOCK)
        WHERE a.SpendDate >= @MonthStart
          AND a.SpendDate < @NextMonth
        GROUP BY a.CampaignID
    ),
    Orders AS
    (
        -- the web shop can send an order twice: keep the first record
        SELECT c.ConversionID, c.VisitorID, c.ConvertedAt, c.RevenueVND,
               ROW_NUMBER() OVER (PARTITION BY c.OrderID ORDER BY c.ConversionID) AS RowNo
        FROM dbo.Conversion c WITH (NOLOCK)
    ),
    Revenue AS
    (
        SELECT lt.CampaignID, SUM(o.RevenueVND) AS RevenueVND
        FROM Orders o
        CROSS APPLY
        (
            -- last campaign touch in the 7 days up to the conversion
            SELECT TOP 1 t.CampaignID
            FROM dbo.Touchpoint t WITH (NOLOCK)
            WHERE t.VisitorID = o.VisitorID
              AND t.CampaignID IS NOT NULL
              AND t.TouchedAt BETWEEN DATEADD(day, -7, o.ConvertedAt) AND o.ConvertedAt
            ORDER BY t.TouchedAt DESC, t.TouchpointID DESC
        ) lt
        WHERE o.RowNo = 1
          AND o.ConvertedAt >= @MonthStart
          AND o.ConvertedAt < @NextMonth
        GROUP BY lt.CampaignID
    )
    SELECT
        @Month                                          AS SpendMonth,
        k.CampaignCode,
        k.CampaignName,
        k.StatusCode,
        CAST(ISNULL(s.SpendUSD, 0) AS decimal(38,2))    AS SpendUSD,
        CAST(ISNULL(r.RevenueVND, 0) AS decimal(38,2))  AS RevenueVND
    FROM dbo.Campaign k WITH (NOLOCK)
    LEFT JOIN Spend s ON s.CampaignID = k.CampaignID
    LEFT JOIN Revenue r ON r.CampaignID = k.CampaignID
    WHERE k.StatusCode <> 'DRAFT'   -- paused campaigns stay in the list, they can still have revenue
    ORDER BY k.CampaignCode;
END;
