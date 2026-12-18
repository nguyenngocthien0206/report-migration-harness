-- Synthetic legacy table (demo). ClosedDate stays empty while the store is open.
CREATE TABLE dbo.Store
(
    StoreID          int            NOT NULL,
    StoreCode        varchar(10)    NOT NULL,
    StoreName        nvarchar(100)  NOT NULL,
    RegionCode       char(3)        NOT NULL,
    ClosedDate       date           NULL,
    CONSTRAINT PK_Store PRIMARY KEY (StoreID)
);
