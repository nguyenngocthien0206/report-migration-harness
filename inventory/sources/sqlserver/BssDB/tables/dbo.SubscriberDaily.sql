-- Synthetic legacy table (demo). Written every night by dbo.usp_LoadSubscriberDaily. Do not update by hand.
CREATE TABLE dbo.SubscriberDaily
(
    SnapshotDate     date           NOT NULL,
    SubscriberID     int            NOT NULL,
    SubscriptionType varchar(8)     NOT NULL,
    IsActive         bit            NOT NULL,
    LastRechargeDate date           NULL,
    ChurnReason      varchar(20)    NULL,
    CONSTRAINT PK_SubscriberDaily PRIMARY KEY (SnapshotDate, SubscriberID)
);
