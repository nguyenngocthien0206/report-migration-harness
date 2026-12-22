-- Reviewed emulation of BssDB.dbo.usp_ExportChurn for the oracle (SPEC 6.6, LGC-001).
-- One SELECT with the meaning of the procedure: the temp table #Base is the CTE Base, and the
-- variable @MonthStart is the column of the CTE Bounds.
-- Parameter: @MonthEnd date. Reads dbo.SubscriberDaily, which the nightly load fills.
WITH Bounds AS
(
    SELECT DATEADD(day, 1 - DAY(@MonthEnd), @MonthEnd) AS MonthStart
),
Base AS
(
    -- base: active on the first day of the month, with a recharge in the 90 days before
    SELECT
        b.SubscriberID,
        b.SubscriptionType,
        CASE WHEN b.IsActive = 1
              AND DATEDIFF(day, b.LastRechargeDate, m.MonthStart) < 90
             THEN 1 ELSE 0 END AS InBase
    FROM dbo.SubscriberDaily b WITH (NOLOCK)
    CROSS JOIN Bounds m
    WHERE b.SnapshotDate = m.MonthStart
)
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
    FROM Base b
    LEFT JOIN dbo.SubscriberDaily e WITH (NOLOCK)
           ON e.SubscriberID = b.SubscriberID
          AND e.SnapshotDate = @MonthEnd
    GROUP BY b.SubscriptionType
) x
ORDER BY x.SubscriptionType;
