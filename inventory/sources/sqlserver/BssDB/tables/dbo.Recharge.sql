-- Synthetic legacy table (demo). RechargedAtUtc comes from the top-up gateway and is UTC, not local time.
CREATE TABLE dbo.Recharge
(
    RechargeID       int            NOT NULL,
    SubscriberID     int            NOT NULL,
    RechargedAtUtc   datetime2(0)   NOT NULL,
    AmountVND        decimal(18,2)  NOT NULL,
    SourceCode       varchar(20)    NOT NULL,
    CONSTRAINT PK_Recharge PRIMARY KEY (RechargeID)
);
