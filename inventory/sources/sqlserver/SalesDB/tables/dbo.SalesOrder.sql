-- Synthetic legacy table (demo). Status: F fulfilled, P pending, C cancelled. AmountVND includes VAT.
CREATE TABLE dbo.SalesOrder
(
    OrderID          int            NOT NULL,
    OrderDate        datetime       NOT NULL,
    RegionCode       char(3)        NOT NULL,
    CustomerID       int            NOT NULL,
    AmountVND        decimal(18,2)  NOT NULL,
    Status           char(1)        NOT NULL,
    ModifiedAt       datetime2(3)   NOT NULL,
    IsDeleted        bit            NOT NULL,
    CONSTRAINT PK_SalesOrder PRIMARY KEY (OrderID)
);
