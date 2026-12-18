-- Synthetic legacy table (demo). StatusCode: ACTIVE, PAUSED, ENDED or DRAFT.
CREATE TABLE dbo.Campaign
(
    CampaignID       int            NOT NULL,
    CampaignCode     varchar(20)    NOT NULL,
    CampaignName     nvarchar(100)  NOT NULL,
    ChannelCode      varchar(20)    NOT NULL,
    StatusCode       varchar(10)    NOT NULL,
    CONSTRAINT PK_Campaign PRIMARY KEY (CampaignID)
);
