# Demo estate

Synthetic legacy estate for the 8 demo reports of SPEC 15.5. Nothing here comes from a real company: names, numbers and addresses are invented, and phone numbers start with `8400`, which no one can dial.

`harness demo setup` runs `demo/generate.py`, which builds the data from a fixed seed, loads it into three databases and starts the file and API sources.

## Where things are

| Path | Content | Written by |
| --- | --- | --- |
| `inventory/sources/sqlserver/<database>/{tables,views,procedures,functions}/dbo.<name>.sql` | T-SQL of the legacy servers | hand |
| `inventory/sources/workbooks/` | the 8 workbooks and the exported VBA text | `demo/generate.py artifacts` |
| `inventory/sources/snapshots/` | result of RET-003 as saved by its users | `demo/generate.py artifacts` |
| `inventory/usage/{object_usage,agent_jobs}.csv` | executions and SQL Agent-like jobs | `demo/generate.py artifacts` |
| `tests/golden/legacy/<ID>/<case>.{oracle,report}.csv` | right answers | `demo/generate.py artifacts` |
| `.local/legacy/*.duckdb`, `.local/drops/adspend/*.csv` | databases and file drops | `harness demo setup` |

Never edit a generated file: change `demo/estate/` and run `uv run python demo/generate.py artifacts`. A test fails when the two differ. Other files in these folders are only listed; `--prune` removes them.

Each case has two answers. `oracle` is what the SQL object returns. `report` is what people read after the workbook applied its own logic.

## Time

- The estate is frozen at 2026-07-03. Business data covers 2026-01-01 to 2026-06-30. Recharges start on 2025-10-01 and inventory snapshots on 2025-12-31, because some rules look back.
- SalesDB and MktDB store server local time (UTC+7). `Recharge.RechargedAtUtc` is UTC.

## SalesDB

| Table | Columns |
| --- | --- |
| `SalesOrder` | `OrderID int`, `OrderDate datetime`, `RegionCode char(3)`, `CustomerID int`, `AmountVND decimal(18,2)`, `Status char(1)`, `ModifiedAt datetime2(3)`, `IsDeleted bit` |
| `SalesOrderLine` | `OrderID int`, `LineNumber int`, `ProductID int`, `StoreID int`, `Quantity int`, `LineAmountVND decimal(18,2)` |
| `SalesReturn` | `ReturnID int`, `OrderID int`, `LineNumber int`, `ReturnDate datetime`, `Quantity int`, `RefundAmountVND decimal(18,2)` |
| `Product` | `ProductID int`, `ProductCode varchar(20)`, `ProductName nvarchar(100)`, `CategoryCode varchar(20)`, `UnitCostVND decimal(18,2)` |
| `Store` | `StoreID int`, `StoreCode varchar(10)`, `StoreName nvarchar(100)`, `RegionCode char(3)`, `ClosedDate date null` |
| `InventorySnapshot` | `SnapshotDate date`, `StoreID int`, `ProductID int`, `QuantityOnHand int`, `UnitCostVND decimal(18,2)` |
| `Customer` | `CustomerID int`, `CustomerName nvarchar(100)`, `Email varchar(200)` |

An order amount is the sum of its lines, both including 10 percent VAT. Order status: `F` fulfilled, `P` pending, `C` cancelled. Snapshots are taken on the last day of every month.

| Report | Object | Result columns | Cases |
| --- | --- | --- | --- |
| RET-001 | view `dbo.vw_ExportMonthlyRevenue` | `ReportMonth`, `Region`, `NetRevenueRaw`, `OrderCount` | `h1_2026`: all months; `feb_boundary`: `2026-02` |
| RET-002 | procedure `dbo.usp_ExportTopProducts @FromDate date, @ToDate date, @TopN int` | `RankNo int`, `ProductCode`, `ProductName`, `CategoryCode`, `QuantityNet int`, `RevenueNetVND decimal(38,2)` | `q2_2026`: 2026-04-01, 2026-06-30, 20; `mar_2026`: 2026-03-01, 2026-03-31, 10 |
| RET-003 | procedure `dbo.usp_ExportInventoryTurnover @Quarter char(6)` | `StoreCode`, `StoreName`, `StoreStatus varchar(6)` (`OPEN`, `CLOSED`), `CogsVND decimal(38,2)`, `AvgInventoryVND decimal(38,2)`, `Turnover decimal(18,4)` | `2026q2`: `2026Q2`; `2026q1`: `2026Q1` |

Rules:
- **RET-001:** the view is the one of `docs/examples/legacy/`. The workbook rounds `NetRevenueRaw` after the sum.
- **RET-002:** sales of orders that are neither cancelled nor deleted, by `OrderDate`, minus returns of the same kind of orders by `ReturnDate`, whatever the date of the order. Both dates of the range are included. `#Sales` and `#Returns` are temp tables. Rank by net revenue, highest first, then by product code. A product with returns but no sales in the range stays, with negative numbers. Amounts include VAT. The workbook hides category `GIFT` with a pivot filter, so fewer than `@TopN` rows can remain.
- **RET-003:** cost of goods sold (quantity times `Product.UnitCostVND`, neither cancelled nor deleted) divided by the average of two snapshots: the last day before the quarter and the last day of the quarter. Returns do not count. A store is `CLOSED` when `ClosedDate` is on or before the last day of the quarter. Every store has a row. Turnover divides by the average before it is rounded, and is null when there is no inventory. The workbook deletes the closed stores with VBA.

## BssDB

| Table | Columns |
| --- | --- |
| `Subscriber` | `SubscriberID int`, `Msisdn varchar(15)`, `SubscriptionType varchar(8)` (`PREPAID`, `POSTPAID`), `ActivationDate date` |
| `UsageDaily` | `UsageDate date`, `SubscriberID int`, `VoiceMinutes int`, `DataMB int`, `ChargeVND decimal(18,2)` |
| `Recharge` | `RechargeID int`, `SubscriberID int`, `RechargedAtUtc datetime2(0)`, `AmountVND decimal(18,2)`, `SourceCode varchar(20)` |
| `RechargeChannel` | `SourceCode varchar(20)`, `ChannelName varchar(50)` |
| `PortOut` | `PortOutID int`, `SubscriberID int`, `PortOutDate date` |
| `SubscriberDaily` | `SnapshotDate date`, `SubscriberID int`, `SubscriptionType varchar(8)`, `IsActive bit`, `LastRechargeDate date null`, `ChurnReason varchar(20) null` |

`SubscriberDaily` is written only by `dbo.usp_LoadSubscriberDaily @SnapshotDate date`, run every night.

| Report | Object | Result columns | Cases |
| --- | --- | --- | --- |
| TEL-001 | view `dbo.vw_ExportArpu` | `ReportMonth char(7)`, `MsisdnPrefix varchar(6)`, `RevenueVND decimal(38,2)`, `AvgDailyActives decimal(18,4)` | `h1_2026`: all months; `feb_boundary`: `2026-02` |
| TEL-002 | procedure `dbo.usp_ExportChurn @MonthEnd date` | `MonthEnd date`, `SubscriptionType`, `ActiveAtStart int`, `ChurnedCount int`, `ChurnRate decimal(9,4)` | `jun_2026`: 2026-06-30; `feb_2026`: 2026-02-28 |
| TEL-003 | view `dbo.vw_ExportRechargeDaily` | `RechargeHourUtc datetime2(0)`, `Channel varchar(50)`, `RechargeCount int`, `AmountVND decimal(38,2)` | `h1_2026`: 2025-12-31 17:00 to 2026-06-30 16:00; `first_of_june`: 2026-05-31 17:00 to 2026-06-01 16:00 |

Rules:
- **TEL-001:** `MsisdnPrefix` is the first 6 characters. A subscriber is active on a day with a row in `UsageDaily`. `AvgDailyActives` is the number of those rows in the month divided by the number of days of the month. The workbook divides revenue by 1000, hides the test SIM prefixes listed on the sheet `SIM test` with a pivot filter, and computes ARPU as revenue by average actives.
- **`usp_LoadSubscriberDaily`:** replaces the rows of one day, in a transaction. It writes every subscriber activated on or before that day. `LastRechargeDate` is the last recharge on or before that day, by UTC+7 date. A subscriber ported out on or before that day gets `IsActive = 0` and `ChurnReason = 'PORT_OUT'`; everybody else is active, without a reason.
- **TEL-002:** month start is the first day of the month of `@MonthEnd`. `ActiveAtStart` counts active subscribers at month start who recharged less than 90 days before. Of these, `ChurnedCount` counts those who at `@MonthEnd` have a churn reason or a last recharge at least 90 days before. A subscriber without any recharge is not in `ActiveAtStart`. Every subscription type with rows at month start has a row; `ChurnRate` is null when its base is zero. A subscriber without a row at `@MonthEnd` is not churned.
- **TEL-003:** one row per UTC hour and channel. A source code without a row in `RechargeChannel` goes to `OTHER`. The workbook adds 7 hours in Power Query and then groups by date and channel.

## MktDB

| Table | Columns |
| --- | --- |
| `Campaign` | `CampaignID int`, `CampaignCode varchar(20)`, `CampaignName nvarchar(100)`, `ChannelCode varchar(20)`, `StatusCode varchar(10)` (`ACTIVE`, `PAUSED`, `ENDED`, `DRAFT`) |
| `AdSpendDaily` | `SpendDate date`, `CampaignID int`, `SpendUSD decimal(18,2)`, `Impressions int`, `Clicks int` |
| `Touchpoint` | `TouchpointID int`, `VisitorID int`, `CampaignID int null`, `ChannelCode varchar(20)`, `TouchedAt datetime2(0)` |
| `Conversion` | `ConversionID int`, `OrderID varchar(20)`, `VisitorID int`, `ConvertedAt datetime2(0)`, `RevenueVND decimal(18,2)` |
| `FxRateDaily` | `RateDate date`, `CurrencyCode char(3)`, `RateVND decimal(18,4)` |

A direct visit is a touchpoint with channel `DIRECT` and no campaign. Some conversions were recorded twice with the same `OrderID`, date, visitor and revenue.

| Report | Object | Result columns | Cases |
| --- | --- | --- | --- |
| MKT-001 | procedure `dbo.usp_ExportCampaignSpendRevenue @Month char(7)` | `SpendMonth char(7)`, `CampaignCode`, `CampaignName`, `StatusCode`, `SpendUSD decimal(38,2)`, `RevenueVND decimal(38,2)` | `jun_2026`: `2026-06`; `feb_2026`: `2026-02` |
| MKT-002 | view `dbo.vw_ExportTouchpointConversions` | `OrderID`, `ConversionDate date`, `Channel`, `RevenueVND` | `h1_2026`: 2026-01-01 to 2026-06-30; `feb_boundary`: 2026-02-01 to 2026-02-28 |

Rules:
- **MKT-001:** every campaign except drafts, also paused ones and those without spend (zero). Revenue of a conversion in the month goes to the campaign of the last touchpoint with a campaign in the 7 days before it (at the same moment counts, exactly 7 days before counts). On equal times the highest `TouchpointID` wins. A duplicate conversion counts once, by the lowest `ConversionID` of its `OrderID`, before the month is chosen. Revenue whose last touchpoint belongs to a draft campaign is not shown. The workbook converts USD with the rate of the first day of the month, looked up on the hand-kept sheet `Ty gia`.
- **MKT-002:** one row per conversion, duplicates included. The channel is the one of the last touchpoint in the 30 days before that is not direct (bounds and ties as above). It is `DIRECT` only when all touchpoints in that time are direct, and `UNKNOWN` without any. The workbook removes duplicates by `OrderID` with VBA.

## What people read

The `report` answers have these columns. Reports that are not listed keep the columns of their SQL object.

| Report | Columns | Order |
| --- | --- | --- |
| RET-001 | `ReportMonth`, `Region`, `NetRevenue`, `OrderCount` | all columns |
| TEL-001 | `ReportMonth`, `RevenueKVND`, `AvgDailyActives`, `ARPU` (thousand VND) | month |
| TEL-003 | `RechargeDate`, `Channel`, `RechargeCount`, `AmountVND` | all columns |
| MKT-001 | those of the procedure, then `SpendVND` and `ROAS`; `ROAS` is null without spend | `CampaignCode` |
| MKT-002 | `Channel`, `OrderCount`, `RevenueVND` | channel |

RET-003 is ordered by `StoreCode`.

`ARPU` and `ROAS` are rounded to 4 decimals in the golden files. The cells in Excel keep every digit.

## Objects without a report

| Object | Why it exists |
| --- | --- |
| `SalesDB.dbo.fn_QuarterStart(@Quarter char(6)) returns date` | helper of RET-003 |
| `SalesDB.dbo.vw_ExportMonthlyRevenue_OLD` | never used; overlaps with RET-001 |
| `SalesDB.dbo.usp_ExportCustomerList_2019` | never used; cursor and dynamic SQL |
| `BssDB.dbo.vw_ExportPlanMix_TEST` | never used |
| `MktDB.dbo.usp_ExportEmailStats_2018` | never used |

## Files and API

- `.local/drops/adspend/adspend_YYYY-MM-DD.csv`: one file per day, with `spend_date`, `campaign_code`, `spend_usd`, `impressions` and `clicks`.
- `GET /touchpoints?cursor=&limit=&since=` with the header `Authorization: Bearer <token>` returns `{"data": [...], "next_cursor": ...}`. Rows have `touchpoint_id`, `visitor_id`, `campaign_id`, `channel_code` and `touched_at`, with the offset `+07:00`. `since` needs an offset too and returns only later rows. A page holds 100 rows, at most 500. `next_cursor` is null on the last page.

## Modules of `demo/estate/`

| Module | Role |
| --- | --- |
| `catalog.py` | `REPORTS`: object, workbook, cases and quirks of each report |
| `data.py`, `data_retail.py`, `data_telco.py`, `data_marketing.py` | `build(scale, seed)` returns the rows of every table |
| `expected.py`, `expected_*.py` | `oracle(...)` and `report(...)`: the answers, computed in Python without SQL; each quirk can be switched off |
| `ddl.py` | reads the table definitions |
| `load_duckdb.py`, `load_sqlserver.py` | load the databases |
| `workbooks/` | builds the workbooks |
| `sources.py`, `mock_api.py` | file drops and the touchpoint API |
| `run.py` | what `harness demo setup`, `reset` and `mutate` do |
| `mutate.py` | one more day of changes, a schema change (`--drift`) or rows that an incremental load misses (`--gap`) |
| `artifacts.py` | the generated files of the repository |
| `files.py` | the record of what `setup` made, in `.local/demo.json` |

### Interface

```python
from estate.catalog import REPORTS
from estate.data import build
from estate.expected import oracle, report

estate = build(scale=1)                         # estate.tables["SalesDB"]["SalesOrder"] is a list of rows (dicts)
oracle(estate, "RET-001", "h1_2026")            # Table(columns, rows): what the SQL object returns
report(estate, "RET-001", "h1_2026")            # Table: what people read
report(estate, "RET-001", "h1_2026", off={"vat"})  # the same without one quirk
```

Rows of a `Table` are tuples in column order. Values are `Decimal`, `int`, `str`, `date`, `datetime` or `None`. Rows of views are sorted by all columns, rows of procedures keep the order of the procedure.

### Workbooks

| Workbook | Sheets | Logic |
| --- | --- | --- |
| RET-001 | `Data` (table `tblData`), `Bao cao` | column `NetRevenue` `=ROUND(tblData[@NetRevenueRaw],0)`; pivot `pvtRevenue`, chart |
| RET-002 | `Data`, `Bao cao` | pivot `pvtProducts` with a page filter on `CategoryCode` that hides `GIFT` |
| RET-003 | `Data`, `Bao cao` | VBA `XoaCuaHangDong` copies `Data` to `Bao cao` and deletes the rows of closed stores |
| TEL-001 | `Data`, `SIM test`, `Bao cao` | column `RevenueKVND` `=tblData[@RevenueVND]/1000`; pivot `pvtArpu` with a page filter on `MsisdnPrefix` and the calculated field `ARPU` |
| TEL-002 | `Data`, `Bao cao` | chart only |
| TEL-003 | `Data`, `Bao cao` | Power Query `NapTien` adds 7 hours; pivot `pvtChannel` |
| MKT-001 | `Data`, `Ty gia` | columns `SpendVND` (`VLOOKUP` into `Ty gia`) and `ROAS` |
| MKT-002 | `Data`, `Khong trung`, `Bao cao` | VBA `XoaTrung` copies `Data` to `Khong trung` and removes duplicates by `OrderID`; pivot `pvtChannel` |
