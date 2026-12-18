-- Synthetic legacy table (demo). Invented names and addresses only.
CREATE TABLE dbo.Customer
(
    CustomerID       int            NOT NULL,
    CustomerName     nvarchar(100)  NOT NULL,
    Email            varchar(200)   NOT NULL,
    CONSTRAINT PK_Customer PRIMARY KEY (CustomerID)
);
