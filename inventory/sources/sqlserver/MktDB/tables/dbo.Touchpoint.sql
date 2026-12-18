-- Synthetic legacy table (demo). Direct visits have ChannelCode DIRECT and no campaign.
CREATE TABLE dbo.Touchpoint
(
    TouchpointID     int            NOT NULL,
    VisitorID        int            NOT NULL,
    CampaignID       int            NULL,
    ChannelCode      varchar(20)    NOT NULL,
    TouchedAt        datetime2(0)   NOT NULL,
    CONSTRAINT PK_Touchpoint PRIMARY KEY (TouchpointID)
);
