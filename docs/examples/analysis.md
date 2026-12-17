# RET-001 · Analysis

<!-- Required sections (DOC-001): Purpose, Business rules, Workbook logic, Column mapping, Lineage, Distribution, Security, Risks and open questions, Parity diagnosis log -->

## Purpose
Net revenue excluding VAT and order count per month and region. A retail analyst runs `dbo.vw_ExportMonthlyRevenue` each month, pastes the result into `Doanh thu theo thang.xlsx`, refreshes a pivot (region by month) and saves the file to the retail share.

## Business rules

| # | Rule | Evidence | Migration consequence |
| --- | --- | --- | --- |
| 1 | VAT removed with `AmountVND / 1.1` | `legacy/vw_ExportMonthlyRevenue.sql` line 9 | Mart computes `gross_amount / 1.1`; no net column exists upstream |
| 2 | Rounding after summing | Excel formula `=ROUND(tblData[@NetRevenueRaw],0)` on sheet Data, E2:E19, applied to the SQL sum | Round the sum per month and region, never per row (workbook logic, negative test required by LGC-003) |
| 3 | Pending orders included; only cancelled excluded | `WHERE o.Status <> 'C'` | Filter `order_status <> 'cancelled'`, not `= 'fulfilled'` |
| 4 | Soft-deleted rows excluded | `o.IsDeleted = 0` | Filter `not is_deleted` |
| 5 | Region trimmed | `RTRIM(o.RegionCode)` | Staging trims `region_code` |
| 6 | Month from server local time | `CONVERT(char(7), OrderDate, 120)`, server is UTC+7 | Use local `order_date`; no UTC conversion |
| 7 | `WITH (NOLOCK)` | view definition | Dirty reads possible in legacy; recon L2 window excludes the current day |

## Workbook logic

| Item | Location | Disposition |
| --- | --- | --- |
| ROUND column `NetRevenue` | Data!E2:E19 | `mart` (rule 2) |
| Pivot `pvtRevenue`: rows Region, columns ReportMonth, sum of NetRevenue and OrderCount, grand totals | Bao cao | `semantic` for the sums, `report` for the layout |
| Column chart by region | Bao cao | `report` |
| Power Query, VBA, manual reference sheets | none found | n/a |

## Column mapping

| Legacy | Target | Note |
| --- | --- | --- |
| ReportMonth | report_month | YYYY-MM |
| Region | region | trimmed |
| NetRevenueRaw, then Excel ROUND | net_revenue | rules 1-4; parity uses `legacy_expr: round(NetRevenueRaw, 0)` |
| OrderCount | order_count | rules 3-4 |

## Lineage
`SalesDB.dbo.SalesOrder` -> `ing.salesdb.sales_order` -> `land.sales.sales_order` -> `in.sales.orders` -> `mart.retail.monthly_net_revenue`.

## Distribution
Owner interview 2026-12-18 (synthetic): the analyst runs the export on business days 1 to 3, saves `Doanh thu theo thang <month>.xlsx` to the retail share, and region managers open it there. Replaced by delivery `dlv.retail.ret_001_monthly_excel` (Excel report from `rpt.retail.monthly_net_revenue`).

## Security
The workbook had no row-level filtering; every reader of the share saw all regions. The target keeps this behavior (no personas). Restricting by region later is a governance change request, not part of parity.

## Risks and open questions
- Whether pending orders should count as revenue is a finance question; legacy behavior is kept and the question is logged for after cutover.
- The workbook snapshot is as of 2026-07-03; L3b against it is informational because orders for June could still change after that date.

## Parity diagnosis log
- Run 1: OrderCount lower in target by 3-6 percent for all keys. Hypothesis: status filter. Fix: include pending. Run 2: green.
