"""What the T-SQL of the demo estate does, written by hand from the files and SPEC 15.5.

This table is the independent check on the generated golden bundles. Never fill it from the output
of the extractor: read `inventory/sources/sqlserver/` and correct it by hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SQL_SERVER = ROOT / "inventory" / "sources" / "sqlserver"
USAGE = ROOT / "inventory" / "usage"

# The export object of each report (SPEC 15.5).
REPORT_OBJECTS = {
    "RET-001": "SalesDB.dbo.vw_ExportMonthlyRevenue",
    "RET-002": "SalesDB.dbo.usp_ExportTopProducts",
    "RET-003": "SalesDB.dbo.usp_ExportInventoryTurnover",
    "TEL-001": "BssDB.dbo.vw_ExportArpu",
    "TEL-002": "BssDB.dbo.usp_ExportChurn",
    "TEL-003": "BssDB.dbo.vw_ExportRechargeDaily",
    "MKT-001": "MktDB.dbo.usp_ExportCampaignSpendRevenue",
    "MKT-002": "MktDB.dbo.vw_ExportTouchpointConversions",
}
LOADER = "BssDB.dbo.usp_LoadSubscriberDaily"
QUARTER_START = "SalesDB.dbo.fn_QuarterStart"


@dataclass(frozen=True)
class Expected:
    """One object. Tables are written without `<Database>.dbo.`, columns by table."""

    kind: str
    role: str
    recommendation: str
    executions: int
    reads: dict[str, str]
    # More than one number where SPEC does not say whether APPLY or a comma counts as a join.
    joins: tuple[int, ...]
    writes: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    parameters: tuple[tuple[str, str], ...] = ()
    parse_status: str = "complete"


OBJECTS: dict[str, Expected] = {
    "SalesDB.dbo.vw_ExportMonthlyRevenue": Expected(
        kind="view",
        role="export",
        recommendation="migrate",
        executions=14,
        reads={"SalesOrder": "AmountVND IsDeleted OrderDate RegionCode Status"},
        joins=(0,),
    ),
    "SalesDB.dbo.vw_ExportMonthlyRevenue_OLD": Expected(
        kind="view",
        role="export",
        recommendation="retire",
        executions=0,
        reads={
            "SalesOrder": "OrderDate OrderID RegionCode Status",
            "SalesOrderLine": "LineAmountVND OrderID",
        },
        joins=(0, 1),
    ),
    "SalesDB.dbo.usp_ExportTopProducts": Expected(
        kind="procedure",
        role="export",
        recommendation="migrate",
        executions=27,
        reads={
            "Product": "CategoryCode ProductCode ProductID ProductName",
            "SalesOrder": "IsDeleted OrderDate OrderID Status",
            "SalesOrderLine": "LineAmountVND LineNumber OrderID ProductID Quantity",
            "SalesReturn": "LineNumber OrderID Quantity RefundAmountVND ReturnDate",
        },
        joins=(5,),  # lines 28, 42, 44, 66, 68
        parameters=(("@FromDate", "date"), ("@ToDate", "date"), ("@TopN", "int")),
    ),
    "SalesDB.dbo.usp_ExportInventoryTurnover": Expected(
        kind="procedure",
        role="export",
        recommendation="migrate",
        executions=4,
        reads={
            "InventorySnapshot": "QuantityOnHand SnapshotDate StoreID UnitCostVND",
            "Product": "ProductID UnitCostVND",
            "SalesOrder": "IsDeleted OrderDate OrderID Status",
            "SalesOrderLine": "OrderID ProductID Quantity StoreID",
            "Store": "ClosedDate StoreCode StoreID StoreName",
        },
        joins=(4,),  # lines 24, 25, 47, 48
        depends_on=(QUARTER_START,),
        parameters=(("@Quarter", "char(6)"),),
    ),
    "SalesDB.dbo.usp_ExportCustomerList_2019": Expected(
        kind="procedure",
        role="export",
        recommendation="retire",
        executions=0,
        # The dynamic SQL also reads Customer and SalesOrder. That is for a person to find out.
        reads={"Store": "RegionCode"},
        joins=(0,),
        parse_status="partial",
    ),
    QUARTER_START: Expected(
        kind="function",
        role="helper",
        recommendation="absorb",
        executions=4,
        reads={},
        joins=(0,),
        parameters=(("@Quarter", "char(6)"),),
    ),
    "BssDB.dbo.vw_ExportArpu": Expected(
        kind="view",
        role="export",
        recommendation="migrate",
        executions=12,
        reads={
            "Subscriber": "Msisdn SubscriberID",
            "UsageDaily": "ChargeVND SubscriberID UsageDate",
        },
        joins=(1,),
    ),
    "BssDB.dbo.vw_ExportPlanMix_TEST": Expected(
        kind="view",
        role="export",
        recommendation="retire",
        executions=0,
        reads={"Subscriber": "ActivationDate SubscriptionType"},
        joins=(0,),
    ),
    "BssDB.dbo.usp_ExportChurn": Expected(
        kind="procedure",
        role="export",
        recommendation="migrate",
        executions=7,
        reads={
            "SubscriberDaily": "ChurnReason IsActive LastRechargeDate SnapshotDate SubscriberID "
            "SubscriptionType"
        },
        joins=(1,),
        parameters=(("@MonthEnd", "date"),),
    ),
    "BssDB.dbo.vw_ExportRechargeDaily": Expected(
        kind="view",
        role="export",
        recommendation="migrate",
        executions=121,
        reads={
            "Recharge": "AmountVND RechargedAtUtc SourceCode",
            "RechargeChannel": "ChannelName SourceCode",
        },
        joins=(1,),
    ),
    LOADER: Expected(
        kind="procedure",
        role="etl",
        recommendation="absorb",
        executions=180,
        reads={
            "PortOut": "PortOutDate SubscriberID",
            "Recharge": "RechargedAtUtc SubscriberID",
            "Subscriber": "ActivationDate SubscriberID SubscriptionType",
        },
        joins=(2,),
        writes=("SubscriberDaily",),
        parameters=(("@SnapshotDate", "date"),),
    ),
    "MktDB.dbo.usp_ExportCampaignSpendRevenue": Expected(
        kind="procedure",
        role="export",
        recommendation="migrate",
        executions=9,
        reads={
            "AdSpendDaily": "CampaignID SpendDate SpendUSD",
            "Campaign": "CampaignCode CampaignID CampaignName StatusCode",
            "Conversion": "ConversionID ConvertedAt OrderID RevenueVND VisitorID",
            "Touchpoint": "CampaignID TouchedAt TouchpointID VisitorID",
        },
        joins=(2, 3),  # lines 56, 57 and the CROSS APPLY of line 33
        parameters=(("@Month", "char(7)"),),
    ),
    "MktDB.dbo.usp_ExportEmailStats_2018": Expected(
        kind="procedure",
        role="export",
        recommendation="retire",
        executions=0,
        reads={
            "Campaign": "CampaignCode CampaignID",
            "Touchpoint": "CampaignID ChannelCode TouchedAt VisitorID",
        },
        joins=(1,),
    ),
    "MktDB.dbo.vw_ExportTouchpointConversions": Expected(
        kind="view",
        role="export",
        recommendation="migrate",
        executions=16,
        reads={
            "Conversion": "ConvertedAt OrderID RevenueVND VisitorID",
            "Touchpoint": "ChannelCode TouchedAt TouchpointID VisitorID",
        },
        joins=(0, 1),  # the OUTER APPLY of line 11
    ),
}


def source_file(name: str) -> Path:
    """The script of an object, such as `SalesDB.dbo.fn_QuarterStart`."""
    database, _, rest = name.partition(".")
    found = sorted((SQL_SERVER / database).glob(f"*/{rest}.sql"))
    assert len(found) == 1, f"expected one file for {name}, found {found}"
    return found[0]


def full_names(name: str, tables: tuple[str, ...] | dict[str, str]) -> list[str]:
    """Add database and schema of the object to its tables."""
    return sorted(f"{name.partition('.')[0]}.dbo.{table}" for table in tables)


def expected_columns(name: str) -> list[str]:
    """`Table.Column` of every table the object reads."""
    reads = OBJECTS[name].reads
    return sorted(f"{table}.{column}" for table in reads for column in reads[table].split())


# --- procedural features ------------------------------------------------------------------------

LIST_FEATURES = (
    "temp_tables",
    "table_variables",
    "cursors",
    "loops",
    "dynamic_sql",
    "transactions",
    "writes",
    "return_codes",
    "error_handling",
    "linked_servers",
)
# Object -> feature -> (text that names it, first and last line where it can be reported).
# Every feature that is missing here must be empty. No object returns several result sets.
FEATURES: dict[str, dict[str, list[tuple[str, int, int]]]] = {
    "SalesDB.dbo.usp_ExportTopProducts": {
        "temp_tables": [("#Sales", 22, 33), ("#Returns", 36, 49)],
    },
    "SalesDB.dbo.usp_ExportInventoryTurnover": {
        "temp_tables": [("#Cogs", 20, 30), ("#Inventory", 33, 38)],
    },
    "SalesDB.dbo.usp_ExportCustomerList_2019": {
        "temp_tables": [("#List", 10, 17)],
        "cursors": [("curRegion", 19, 20)],
        "loops": [("WHILE", 25, 25)],
        "dynamic_sql": [("EXEC", 34, 34)],
    },
    "BssDB.dbo.usp_ExportChurn": {
        "temp_tables": [("#Base", 14, 22)],
    },
    LOADER: {
        "transactions": [("", 15, 15)],
        "writes": [("SubscriberDaily", 17, 18), ("SubscriberDaily", 20, 42)],
        "error_handling": [("", 14, 14)],
    },
}

# --- statements of the body ---------------------------------------------------------------------

# Object -> first line of the body, then kind and line of every statement, in source order.
STATEMENTS: dict[str, tuple[int, str]] = {
    "SalesDB.dbo.usp_ExportTopProducts": (
        12,
        "BEGIN 12, SET 13, DECLARE 16, SET 17, IF 19, DROP 19, IF 20, DROP 20, SELECT 22, "
        "SELECT 36, SELECT 51, DROP 71, DROP 72, END 73",
    ),
    "SalesDB.dbo.usp_ExportInventoryTurnover": (
        10,
        "SET 10, DECLARE 12, SELECT 14, SELECT 15, SELECT 16, SELECT 20, SELECT 33, SELECT 40",
    ),
    "SalesDB.dbo.usp_ExportCustomerList_2019": (
        5,
        "BEGIN 5, SET 6, DECLARE 8, CREATE 10, DECLARE 19, OPEN 22, FETCH 23, WHILE 25, BEGIN 26, "
        "SET 27, EXEC 34, FETCH 36, END 37, CLOSE 39, DEALLOCATE 40, SELECT 42, END 45",
    ),
    QUARTER_START: (5, "BEGIN 5, DECLARE 6, SET 8, SET 9, RETURN 11, END 12"),
    "SalesDB.dbo.vw_ExportMonthlyRevenue": (5, "SELECT 5"),
    "SalesDB.dbo.vw_ExportMonthlyRevenue_OLD": (5, "SELECT 5"),
    "BssDB.dbo.vw_ExportArpu": (5, "SELECT 5"),
    "BssDB.dbo.vw_ExportPlanMix_TEST": (5, "SELECT 5"),
    "BssDB.dbo.vw_ExportRechargeDaily": (6, "SELECT 6"),
    "BssDB.dbo.usp_ExportChurn": (
        7,
        "BEGIN 7, SET 8, DECLARE 10, SET 11, SELECT 14, SELECT 24, DROP 48, END 49",
    ),
    LOADER: (
        6,
        "BEGIN 6, SET 7, SET 8, DECLARE 11, SET 12, BEGIN TRY 14, BEGIN TRANSACTION 15, DELETE 17, "
        "INSERT 20, COMMIT 44, END TRY 45, BEGIN CATCH 46, IF 47, ROLLBACK 47, THROW 48, "
        "END CATCH 49, END 50",
    ),
    "MktDB.dbo.usp_ExportCampaignSpendRevenue": (
        7,
        "BEGIN 7, SET 8, DECLARE 10, SET 11, SET 12, SELECT 14, END 60",
    ),
    "MktDB.dbo.usp_ExportEmailStats_2018": (4, "SET 4, SELECT 6"),
    "MktDB.dbo.vw_ExportTouchpointConversions": (5, "SELECT 5"),
}
