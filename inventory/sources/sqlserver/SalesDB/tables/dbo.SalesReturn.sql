-- Synthetic legacy table (demo). One row per returned order line and return date. RefundAmountVND includes VAT.
CREATE TABLE dbo.SalesReturn
(
    ReturnID         int            NOT NULL,
    OrderID          int            NOT NULL,
    LineNumber       int            NOT NULL,
    ReturnDate       datetime       NOT NULL,
    Quantity         int            NOT NULL,
    RefundAmountVND  decimal(18,2)  NOT NULL,
    CONSTRAINT PK_SalesReturn PRIMARY KEY (ReturnID)
);
