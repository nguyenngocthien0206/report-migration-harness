-- Synthetic legacy table (demo). Stock count on the last day of every month, with the unit cost of that day.
CREATE TABLE dbo.InventorySnapshot
(
    SnapshotDate     date           NOT NULL,
    StoreID          int            NOT NULL,
    ProductID        int            NOT NULL,
    QuantityOnHand   int            NOT NULL,
    UnitCostVND      decimal(18,2)  NOT NULL,
    CONSTRAINT PK_InventorySnapshot PRIMARY KEY (SnapshotDate, StoreID, ProductID)
);
