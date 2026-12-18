-- Synthetic legacy table (demo). Maps gateway source codes to the channel names used in reports.
CREATE TABLE dbo.RechargeChannel
(
    SourceCode       varchar(20)    NOT NULL,
    ChannelName      varchar(50)    NOT NULL,
    CONSTRAINT PK_RechargeChannel PRIMARY KEY (SourceCode)
);
