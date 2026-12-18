-- Synthetic legacy table (demo). Numbers moved to another operator.
CREATE TABLE dbo.PortOut
(
    PortOutID        int            NOT NULL,
    SubscriberID     int            NOT NULL,
    PortOutDate      date           NOT NULL,
    CONSTRAINT PK_PortOut PRIMARY KEY (PortOutID)
);
