-- Synthetic legacy table (demo). SubscriptionType: PREPAID or POSTPAID.
CREATE TABLE dbo.Subscriber
(
    SubscriberID     int            NOT NULL,
    Msisdn           varchar(15)    NOT NULL,
    SubscriptionType varchar(8)     NOT NULL,
    ActivationDate   date           NOT NULL,
    CONSTRAINT PK_Subscriber PRIMARY KEY (SubscriberID)
);
