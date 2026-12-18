-- Synthetic legacy table (demo). The web shop may send the same OrderID twice.
CREATE TABLE dbo.Conversion
(
    ConversionID     int            NOT NULL,
    OrderID          varchar(20)    NOT NULL,
    VisitorID        int            NOT NULL,
    ConvertedAt      datetime2(0)   NOT NULL,
    RevenueVND       decimal(18,2)  NOT NULL,
    CONSTRAINT PK_Conversion PRIMARY KEY (ConversionID)
);
