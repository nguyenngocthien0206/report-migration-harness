-- Synthetic legacy table (demo). One row per subscriber and day with usage.
CREATE TABLE dbo.UsageDaily
(
    UsageDate        date           NOT NULL,
    SubscriberID     int            NOT NULL,
    VoiceMinutes     int            NOT NULL,
    DataMB           int            NOT NULL,
    ChargeVND        decimal(18,2)  NOT NULL,
    CONSTRAINT PK_UsageDaily PRIMARY KEY (UsageDate, SubscriberID)
);
