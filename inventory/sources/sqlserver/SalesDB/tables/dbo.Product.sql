-- Synthetic legacy table (demo). UnitCostVND is the current cost.
CREATE TABLE dbo.Product
(
    ProductID        int            NOT NULL,
    ProductCode      varchar(20)    NOT NULL,
    ProductName      nvarchar(100)  NOT NULL,
    CategoryCode     varchar(20)    NOT NULL,
    UnitCostVND      decimal(18,2)  NOT NULL,
    CONSTRAINT PK_Product PRIMARY KEY (ProductID)
);
