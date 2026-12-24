# RET-001 · Analysis

<!-- Required sections (DOC-001): Purpose, Business rules, Workbook logic, Column mapping, Lineage, Distribution, Security, Risks and open questions, Parity diagnosis log -->

## Purpose
Net revenue excluding VAT and order count per month and region. A retail analyst runs `dbo.vw_ExportMonthlyRevenue`, pastes the result into `Doanh thu theo thang.xlsx` and refreshes a pivot (region by month).

## Business rules

| # | Rule | Evidence | Migration consequence |
| --- | --- | --- | --- |
| 1 | VAT removed with `AmountVND / 1.1` | `legacy/vw_ExportMonthlyRevenue.sql` line 8 | Mart computes `gross_amount / 1.1`; no net column exists upstream |
| 2 | Rounding after summing | Workbook formula `=ROUND(tblData[@NetRevenueRaw],0)`, Data!E2:E19, on the SQL sum | Round the sum per month and region, never per row (wrong transform `round_per_row`) |
| 3 | Pending orders included; only cancelled excluded | line 11, `o.Status <> 'C'` | Filter `order_status <> 'cancelled'`, not `= 'fulfilled'` |
| 4 | Soft-deleted rows excluded | line 12, `o.IsDeleted = 0` | Filter `not is_deleted` |
| 5 | Region trimmed | line 7, `RTRIM(o.RegionCode)` | Staging trims `region_code` |
| 6 | Month from server local time | line 6, `CONVERT(char(7), o.OrderDate, 120)`; the server is on UTC+7 | The mart formats the month in the business timezone |
| 7 | `WITH (NOLOCK)` | line 10 | The legacy could read uncommitted rows; the new load does not |

## Workbook logic

| Item | Location | Disposition |
| --- | --- | --- |
| ROUND column `NetRevenue` | Data!E2:E19 | `mart` (rule 2) |
| Pivot `pvtRevenue`: sums of NetRevenue and OrderCount | Bao cao | `semantic`: `net_revenue` and `orders_count` of the retail pack |
| Pivot `pvtRevenue`: rows Region, columns ReportMonth, grand totals | Bao cao | `report` |
| Column chart by region | Bao cao | `report` |
| Power Query, VBA, manual reference sheets | none found | none |

## Column mapping

| Legacy | Target | Note |
| --- | --- | --- |
| ReportMonth | report_month | YYYY-MM |
| Region | region | trimmed |
| NetRevenueRaw, then ROUND in the workbook | net_revenue | rules 1 to 4; parity uses `legacy_expr: round(NetRevenueRaw, 0)` |
| OrderCount | order_count | rules 3 and 4 |

## Lineage
`SalesDB.dbo.SalesOrder` -> `ing.salesdb.sales_order` -> `land.sales.sales_order` -> `in.sales.orders` -> `mart.retail.monthly_net_revenue`.

## Distribution
The usage log shows 14 runs in 180 days, the last on 2026-07-01, by `retail-analyst`. The file name comes from the workbook. The channel and the readers in the manifest are assumptions of the synthetic estate, for the owner to confirm. The delivery that replaces the file is decided before G5.

## Security
The workbook has no row-level filter: every reader sees all regions. The target keeps this. No personal data is in the output.

## Risks and open questions
- Whether pending orders are revenue is a question for finance. The legacy rule is kept.
- The workbook holds the numbers of 2026-07-03. The comparison with it is informational, because orders of June could still change after that day.
- The control figures of February 2026 are synthetic. They are computed from the demo estate in Python and count only with the signature of the data owner (G2).

## Parity diagnosis log
- 2026-12-22 (`parity`): both cases green, against the emulated view and the workbook snapshot.
- 2026-12-24 (`industry-packs`): the columns name pack metrics, so V8 runs. V9 has the same rows and totals as before.
