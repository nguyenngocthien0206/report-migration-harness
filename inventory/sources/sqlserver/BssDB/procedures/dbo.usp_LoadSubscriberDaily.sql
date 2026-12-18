-- Synthetic legacy ETL procedure (demo). Nightly load of dbo.SubscriberDaily.
-- Safe to run again for the same day: the rows of that day are replaced.
CREATE PROCEDURE dbo.usp_LoadSubscriberDaily
    @SnapshotDate date
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    -- Recharge is in UTC. The local day (UTC+7) ends at 17:00 UTC.
    DECLARE @DayEndUtc datetime2(0);
    SET @DayEndUtc = DATEADD(hour, 17, CAST(@SnapshotDate AS datetime2(0)));

    BEGIN TRY
        BEGIN TRANSACTION;

        DELETE FROM dbo.SubscriberDaily
        WHERE SnapshotDate = @SnapshotDate;

        INSERT INTO dbo.SubscriberDaily
            (SnapshotDate, SubscriberID, SubscriptionType, IsActive, LastRechargeDate, ChurnReason)
        SELECT
            @SnapshotDate,
            s.SubscriberID,
            s.SubscriptionType,
            CASE WHEN p.SubscriberID IS NULL THEN 1 ELSE 0 END,
            r.LastRechargeDate,
            -- numbers moved to another operator are reported as churn from the port-out day on
            CASE WHEN p.SubscriberID IS NULL THEN NULL ELSE 'PORT_OUT' END
        FROM dbo.Subscriber AS s
        LEFT JOIN (
            SELECT SubscriberID, CAST(DATEADD(hour, 7, MAX(RechargedAtUtc)) AS date) AS LastRechargeDate
            FROM dbo.Recharge
            WHERE RechargedAtUtc < @DayEndUtc
            GROUP BY SubscriberID
        ) AS r ON r.SubscriberID = s.SubscriberID
        LEFT JOIN (
            SELECT DISTINCT SubscriberID
            FROM dbo.PortOut
            WHERE PortOutDate <= @SnapshotDate
        ) AS p ON p.SubscriberID = s.SubscriberID
        WHERE s.ActivationDate <= @SnapshotDate;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH;
END;
