# RET-003 · Analysis

<!-- Required sections (DOC-001): Purpose, Business rules, Workbook logic, Column mapping, Lineage, Distribution, Security, Risks and open questions, Parity diagnosis log -->

## Purpose
How fast each store sells its stock in a quarter. A supply analyst runs `dbo.usp_ExportInventoryTurnover` after the quarter closes, pastes the result into `Vong quay ton kho.xlsm` and runs a macro that removes the closed stores.

## Business rules

| # | Rule | Evidence | Migration consequence |
| --- | --- | --- | --- |
| 1 | Cost of goods sold uses the product cost of today | `legacy/usp_ExportInventoryTurnover.sql` lines 19 to 21 | `unit_cost` of `in.sales.order_lines` is the current cost |
| 2 | Returns are not deducted from the cost | line 19 | No returns in the transform |
| 3 | Pending orders included; cancelled and deleted ones excluded | lines 28 and 29 | Same filters as RET-001 |
| 4 | Average stock is the mean of two counts: the day before the quarter and its last day | lines 33 to 37 | `in.inventory.quarterly_stock` holds only these counts (wrong transform `all_month_ends`) |
| 5 | A missing count is zero stock and still divides by 2 | line 34 | Opening or closing 0 when there is no count |
| 6 | Each count has the unit cost of its own day | line 34 | `opening_unit_cost` and `closing_unit_cost` |
| 7 | Every store is returned, also one without sales or stock | lines 46 to 48, `LEFT JOIN` from `Store` | The mart starts from every store of every quarter |
| 8 | Without stock the turnover is empty; without sales it is 0 | line 45 | `safe_divide` with a cost of 0 |
| 9 | A store is closed when its closing date is on or before the last day of the quarter | line 42 | Same comparison in the mart |

## Workbook logic

| Item | Location | Disposition |
| --- | --- | --- |
| Macro deletes the rows with StoreStatus CLOSED | Module1, `XoaCuaHangDong` line 19 | `mart` (wrong transform `closed_included`) |
| Macro clears the report sheet and copies the export | Module1, `XoaCuaHangDong` lines 14 and 15 | `drop` |
| Formulas, pivots, Power Query | none found | none |

The harness read the macro as exported text and never ran it. A person has to read the module once, because it decides which stores people see.

## Column mapping

| Legacy | Target | Note |
| --- | --- | --- |
| @Quarter | quarter_start_date | 2026Q2 is 2026-04-01 |
| StoreCode | store_code | |
| StoreName | store_name | |
| StoreStatus | not kept | Closed stores have no row (rule 9) |
| CogsVND | cost_of_goods_sold | rules 1 to 3 |
| AvgInventoryVND | average_inventory_value | rules 4 to 6 |
| Turnover | inventory_turnover | rule 8, 4 decimals |

## Lineage
- `SalesDB.dbo.SalesOrder`, `SalesOrderLine`, `Product`, `Store` -> landing -> staging -> `in.sales.order_lines`
- `SalesDB.dbo.InventorySnapshot` -> landing -> `in.inventory.stock_counts` -> `in.inventory.quarterly_stock`
- both and `in.sales.stores` -> `mart.retail.inventory_turnover`

The function `dbo.fn_QuarterStart` is replaced by `date_trunc('quarter', ...)`.

## Distribution
The usage log shows 4 runs in 180 days, the last on 2026-07-01, by `supply-analyst`. The channel and the readers in the manifest are assumptions of the synthetic estate, for the owner to confirm. The delivery that replaces the file is decided before G5.

## Security
The workbook has no row-level filter and no personal data. The target keeps this.

## Risks and open questions
- The oracle is one saved result, for 2026Q2. It cannot answer another quarter, so parity has one case and PAR-003 needs a waiver of the owner. The cost and the average stock of the first quarter equal the control figure `stock_close`, which is synthetic, computed in Python from the demo estate. A test compares the turnover of that quarter.
- The current quarter has no closing count yet, so its average is half of the opening stock. The legacy gives the same when it runs before the quarter ends. Read a quarter only after it closed.
- With the cost of today, an old quarter changes when a product cost changes. The saved result does not, so the comparison can break later without a mistake in the mart.

## Parity diagnosis log
- 2026-12-24: first run green, 7 open stores.
