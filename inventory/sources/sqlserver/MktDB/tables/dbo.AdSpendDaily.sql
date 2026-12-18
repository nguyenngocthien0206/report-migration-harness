-- Synthetic legacy table (demo). Loaded from the daily spend files. Amounts are in USD.
CREATE TABLE dbo.AdSpendDaily
(
    SpendDate        date           NOT NULL,
    CampaignID       int            NOT NULL,
    SpendUSD         decimal(18,2)  NOT NULL,
    Impressions      int            NOT NULL,
    Clicks           int            NOT NULL,
    CONSTRAINT PK_AdSpendDaily PRIMARY KEY (SpendDate, CampaignID)
);
