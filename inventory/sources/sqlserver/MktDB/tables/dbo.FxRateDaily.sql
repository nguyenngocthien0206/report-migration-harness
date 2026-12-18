-- Synthetic legacy table (demo). VND for one unit of the currency.
CREATE TABLE dbo.FxRateDaily
(
    RateDate         date           NOT NULL,
    CurrencyCode     char(3)        NOT NULL,
    RateVND          decimal(18,4)  NOT NULL,
    CONSTRAINT PK_FxRateDaily PRIMARY KEY (RateDate, CurrencyCode)
);
