-- Synthetic legacy table (demo). LineAmountVND includes VAT; the lines add up to SalesOrder.AmountVND.
CREATE TABLE dbo.SalesOrderLine
(
    OrderID          int            NOT NULL,
    LineNumber       int            NOT NULL,
    ProductID        int            NOT NULL,
    StoreID          int            NOT NULL,
    Quantity         int            NOT NULL,
    LineAmountVND    decimal(18,2)  NOT NULL,
    CONSTRAINT PK_SalesOrderLine PRIMARY KEY (OrderID, LineNumber)
);
