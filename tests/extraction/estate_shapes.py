"""Result columns of the demo estate, worked out by hand with the type rules of T-SQL.

Nullability follows what SQL Server 2019 says about the same kind of expression in
`server_answers.json`: CAST, CONVERT, RTRIM, COUNT, dates and arithmetic can always be null, even
over columns that are NOT NULL. ISNULL with a constant cannot.
"""

from __future__ import annotations

from typing import NamedTuple

from estate_table import LOADER, QUARTER_START


class Column(NamedTuple):
    """A result column."""

    name: str
    type: str
    nullable: bool


def _shape(*lines: str) -> list[Column]:
    columns = []
    for line in lines:
        name, type_, null = line.split(" ", 2)
        columns.append(Column(name, type_, {"NULL": True, "NOT NULL": False}[null]))
    return columns


SHAPES: dict[str, list[Column]] = {
    "SalesDB.dbo.vw_ExportMonthlyRevenue": _shape(
        "ReportMonth char(7) NULL",
        "Region varchar(3) NULL",  # RTRIM turns char into varchar
        # decimal(18,2) / numeric(2,1) is decimal(23,6); SUM widens the precision to 38
        "NetRevenueRaw decimal(38,6) NULL",
        "OrderCount int NULL",
    ),
    "SalesDB.dbo.usp_ExportTopProducts": _shape(
        "RankNo int NULL",
        "ProductCode varchar(20) NOT NULL",
        "ProductName nvarchar(100) NOT NULL",
        "CategoryCode varchar(20) NOT NULL",
        "QuantityNet int NULL",
        "RevenueNetVND decimal(38,2) NULL",
    ),
    "SalesDB.dbo.usp_ExportInventoryTurnover": _shape(
        "StoreCode varchar(10) NOT NULL",
        "StoreName nvarchar(100) NOT NULL",
        "StoreStatus varchar(6) NULL",
        "CogsVND decimal(38,2) NULL",
        "AvgInventoryVND decimal(38,2) NULL",
        "Turnover decimal(18,4) NULL",
    ),
    "BssDB.dbo.vw_ExportArpu": _shape(
        "ReportMonth char(7) NULL",
        "MsisdnPrefix varchar(6) NULL",
        "RevenueVND decimal(38,2) NULL",
        "AvgDailyActives decimal(18,4) NULL",
    ),
    "BssDB.dbo.usp_ExportChurn": _shape(
        "MonthEnd date NULL",  # a variable can always be null
        "SubscriptionType varchar(8) NOT NULL",  # SELECT INTO keeps NOT NULL of a plain column
        "ActiveAtStart int NULL",
        "ChurnedCount int NULL",
        "ChurnRate decimal(9,4) NULL",
    ),
    "BssDB.dbo.vw_ExportRechargeDaily": _shape(
        "RechargeHourUtc datetime2(0) NULL",
        "Channel varchar(50) NOT NULL",  # ISNULL keeps the type of its first argument
        "RechargeCount int NULL",
        "AmountVND decimal(38,2) NULL",
    ),
    "MktDB.dbo.usp_ExportCampaignSpendRevenue": _shape(
        "SpendMonth char(7) NULL",
        "CampaignCode varchar(20) NOT NULL",
        "CampaignName nvarchar(100) NOT NULL",
        "StatusCode varchar(10) NOT NULL",
        "SpendUSD decimal(38,2) NULL",
        "RevenueVND decimal(38,2) NULL",
    ),
    "MktDB.dbo.vw_ExportTouchpointConversions": _shape(
        "OrderID varchar(20) NOT NULL",
        "ConversionDate date NULL",
        "Channel varchar(20) NOT NULL",
        "RevenueVND decimal(18,2) NOT NULL",
    ),
    # Objects without a report.
    "SalesDB.dbo.vw_ExportMonthlyRevenue_OLD": _shape(
        "ReportYear int NULL",
        "ReportMonthNo int NULL",
        "Region char(3) NOT NULL",
        "GrossRevenue decimal(38,2) NULL",
    ),
    "SalesDB.dbo.usp_ExportCustomerList_2019": _shape(
        "RegionCode char(3) NULL",  # CREATE TABLE without NOT NULL allows null
        "CustomerID int NULL",
        "CustomerName nvarchar(100) NULL",
        "Email varchar(200) NULL",
        "OrderCount int NULL",
    ),
    "BssDB.dbo.vw_ExportPlanMix_TEST": _shape(
        "ActivationMonth char(7) NULL",
        "PrepaidCount int NULL",
        "PostpaidCount int NULL",
    ),
    "MktDB.dbo.usp_ExportEmailStats_2018": _shape(
        "VisitMonth char(7) NULL",
        "CampaignCode varchar(20) NULL",  # LEFT JOIN
        "Visits int NULL",
        "Visitors int NULL",
    ),
}
NO_RESULT_SET = (LOADER, QUARTER_START)
