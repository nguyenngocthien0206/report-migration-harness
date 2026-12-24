# RET-002 · Analysis

<!-- Required sections (DOC-001): Purpose, Business rules, Workbook logic, Column mapping, Lineage, Distribution, Security, Risks and open questions, Parity diagnosis log -->

## Purpose
The products that bring in most revenue in a period, after returns. A retail analyst runs `dbo.usp_ExportTopProducts` for a month or a quarter, pastes the result into `Top san pham.xlsx` and refreshes a pivot that leaves out gifts.

## Business rules

| # | Rule | Evidence | Migration consequence |
| --- | --- | --- | --- |
| 1 | A sale counts on the date of the order | `legacy/usp_ExportTopProducts.sql` lines 29 and 30 | Group sales by `order_date` |
| 2 | A return counts on the day the goods come back, also when the order is older | lines 35, 45 and 46 | Group returns by `return_date` (wrong transform `return_date`) |
| 3 | Pending orders included; cancelled and deleted ones excluded, for sales and returns | lines 31, 32, 47 and 48 | Filter on the status and flag of the order on both inputs |
| 4 | Amounts include VAT, on both sides | `LineAmountVND`, `RefundAmountVND` | No VAT is removed; `revenue_net` is not the pack metric `net_revenue` |
| 5 | A product with returns and no sale in the period is in the list | lines 60 and 66, `FULL OUTER JOIN` | Sales and returns are added up as movements |
| 6 | Equal revenue: the lower product code comes first | lines 52 and 53 | `order by revenue_net desc, product_code asc` (wrong transform `tie_by_id`) |
| 7 | `TOP (@TopN)` is taken before anything is hidden | line 51 | The filter on `rank_number` stands for `@TopN` |

## Workbook logic

| Item | Location | Disposition |
| --- | --- | --- |
| Pivot filter that hides the category GIFT, after the ranking | Bao cao, `pvtProducts` | `refdata`: `ref.retail.gift_category` (wrong transform `gift_included`) |
| Sums of QuantityNet and RevenueNetVND, grand totals | Bao cao, `pvtProducts` | `report` |
| Power Query, VBA, manual reference sheets | none found | none |

Because gifts are hidden after the ranking, people see fewer than `@TopN` products and gaps in the ranks. The mart keeps both.

## Column mapping

| Legacy | Target | Note |
| --- | --- | --- |
| @FromDate, @ToDate | period_type, period_start_date | The procedure takes any two dates; the mart has every calendar month and quarter |
| @TopN | filter on rank_number | The mart holds all ranks |
| RankNo | rank_number | rules 6 and 7 |
| ProductCode | product_code | |
| ProductName | product_name | |
| CategoryCode | category_code | category of today, as in the legacy |
| QuantityNet | quantity_net | rules 1 to 3 |
| RevenueNetVND | revenue_net | rules 1 to 4 |

Months and quarters overlap in `mart.retail.top_products`, so its columns name no pack metric. `mart.retail.product_sales_monthly` holds the same movements by month, gifts included, under the metrics `units_sold`, `gross_merchandise_value`, `units_returned` and `refund_amount`.

## Lineage
- `SalesDB.dbo.SalesOrder`, `SalesOrderLine`, `Product`, `Store` -> landing -> staging -> `in.sales.order_lines`
- `SalesDB.dbo.SalesReturn` -> landing -> staging -> `in.sales.returns`, with the product and status of its order line
- `ref.retail.gift_category` and `in.product.products` -> `in.product.gift_products`
- all of them -> `mart.retail.top_products`; the first two -> `mart.retail.product_sales_monthly`

The legacy does not read `Store`. It is here because `in.sales.order_lines` serves RET-003 too.

## Distribution
The usage log shows 27 runs in 180 days, the last on 2026-07-02, by `retail-analyst`. The channel and the readers in the manifest are assumptions of the synthetic estate, for the owner to confirm. The delivery that replaces the file is decided before G5.

## Security
The workbook has no row-level filter and no personal data. The target keeps this.

## Risks and open questions
- The procedure accepts any range of days. The usage log does not keep the parameters, so nobody can prove that only months and quarters were used. The owner confirms it with G1.
- A gift counts as a gift when its category is one on the last day of the period. The reference table has validity dates, the pivot had none; today both give the same.
- Parity compares March and the second quarter. The other periods are covered by reconciliations: every month and quarter of the ranking ties out to `mart.retail.product_sales_monthly`, and the first quarter equals the control figure `category_review`. That figure is synthetic, computed in Python from the demo estate.
- The category and the name are those of today, so an old period changes when a product moves to another category. The legacy does the same.

## Parity diagnosis log
- 2026-12-24: first run green in both cases, `q2_2026` (13 products of the top 20) and `mar_2026_boundary` (8 of the top 10), ranks included.
