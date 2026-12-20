-- Synthetic legacy export procedure (demo). Monthly churn by subscription type, for "Churn.xlsx".
--   EXEC dbo.usp_ExportChurn @MonthEnd = '2026-06-30'
-- Reads dbo.SubscriberDaily, so the nightly load must have run for both days.
CREATE PROCEDURE dbo.usp_ExportChurn
    @MonthEnd date
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @MonthStart date;
    SET @MonthStart = DATEADD(day, 1 - DAY(@MonthEnd), @MonthEnd);

    -- base: active on the first day of the month, with a recharge in the 90 days before
    SELECT
        b.SubscriberID,
        b.SubscriptionType,
        CASE WHEN b.IsActive = 1
              AND DATEDIFF(day, b.LastRechargeDate, @MonthStart) < 90
             THEN 1 ELSE 0 END AS InBase
    INTO #Base
    FROM dbo.SubscriberDaily b WITH (NOLOCK)
    WHERE b.SnapshotDate = @MonthStart;

    SELECT
        x.MonthEnd,
        x.SubscriptionType,
        x.ActiveAtStart,
        x.ChurnedCount,
        CAST(CAST(x.ChurnedCount AS decimal(18,4)) / NULLIF(x.ActiveAtStart, 0) AS decimal(9,4)) AS ChurnRate
    FROM (
        SELECT
            @MonthEnd       AS MonthEnd,
            b.SubscriptionType,
            SUM(b.InBase)   AS ActiveAtStart,
            -- lost = has a churn reason, or 90 days without recharge at month end
            SUM(CASE WHEN b.InBase = 1
                      AND (e.ChurnReason IS NOT NULL
                           OR DATEDIFF(day, e.LastRechargeDate, @MonthEnd) >= 90)
                     THEN 1 ELSE 0 END) AS ChurnedCount
        FROM #Base b
        LEFT JOIN dbo.SubscriberDaily e WITH (NOLOCK)
               ON e.SubscriberID = b.SubscriberID
              AND e.SnapshotDate = @MonthEnd
        GROUP BY b.SubscriptionType
    ) x
    ORDER BY x.SubscriptionType;

    DROP TABLE #Base;
END;
