<!-- status: draft-needs-sme-review -->
# Retail and e-commerce pack

This pack holds what retail and e-commerce reports share: terms, metrics with fixtures, reference
entities, checks, parity profiles and notes on source systems. It builds on the core pack, whose terms
(business date, reporting currency, snapshot) and checks are not repeated here.

## What it provides

- **Glossary** (`glossary/terms.yaml`): terms on orders, returns, stock, stores and the web shop in
  English and Vietnamese.
- **Metrics** (`metrics/`): 12 KPIs and the 6 parts they are built from, each with at least three
  fixtures whose arithmetic is written in the file.
- **Reference entities** (`reference-contracts/`): the 8 tables the metrics and checks are written against.
- **Checks** (`checks/`): 6 rules in canonical SQL, each with examples that pass and fail.
- **Parity profiles** (`parity-profiles/`): defaults for a migration's parity spec.
- **Source-system notes** (`source-systems/`): common quirks of order, web shop and stock systems, and the
  questions to ask. They describe types of systems, not products.
- **Migrations**: `RET-001` (net revenue by month and region), `RET-002` (best-selling products) and
  `RET-003` (inventory turnover by store).

## Reference entities

| Entity | One row per |
| --- | --- |
| `orders` | order |
| `order_lines` | line of an order, with the date and status of the order |
| `returns` | return of goods from one order line, with the status of the order |
| `inventory_snapshots` | quarter, store and product, with the opening and the closing count |
| `products` | product |
| `stores` | store, web shop or warehouse |
| `customers` | known customer, without names or contact details |
| `web_sessions` | visit to the web shop or app |

All dates are business dates in the time zone of the report; the project's input converts them (D-038).
A metric reads one entity, so lines and returns carry the date, status and delete flag they need.

## Metrics

Daily metrics count by the date in the table; the others have their period start in `period_start`, or
`quarter_start` for the two inventory parts. A period without qualifying rows gives no row.

| Metric | Type | By | Definition |
| --- | --- | --- | --- |
| `gross_merchandise_value` | simple | day of order | Line amounts including VAT, without cancelled orders. |
| `net_revenue` | simple | day of order | Order totals excluding VAT; returns not deducted. |
| `orders_count` | simple | day of order | Orders that are not cancelled and not deleted. |
| `average_order_value` | ratio | day of order | `net_revenue / orders_count` |
| `units_sold` | simple | day of order | Quantities on the order lines; returns not deducted. |
| `basket_size` | ratio | day of order | `units_sold / orders_count` |
| `units_returned` (part) | simple | day of return | Quantities returned. |
| `return_rate` | derived | month | `units_returned / units_sold` |
| `refund_amount` | simple | day of return | Amounts refunded, including VAT. |
| `cost_of_goods_sold` (part) | simple | day of order | Quantity times unit cost; returns not deducted. |
| `average_inventory_value` (part) | simple | quarter | (opening + closing) / 2, at cost. |
| `closing_inventory_units` (part) | simple | quarter | Units on hand on the last day. |
| `inventory_turnover` | derived | quarter | `cost_of_goods_sold / average_inventory_value` |
| `stock_cover_days` | derived | quarter | Average inventory times 90 days, divided by the cost of goods sold. |
| `sell_through_rate` | derived | quarter | Units sold / (units sold + closing units). |
| `web_sessions_count` (part) | simple | day of visit | Visits, bots left out. |
| `converted_sessions_count` (part) | simple | day of visit | Visits with at least one order. |
| `conversion_rate` | ratio | day of visit | `converted_sessions_count / web_sessions_count` |

A ratio of a month or a quarter is computed from the totals of the period, never from daily ratios.
Rounding happens after aggregation: `net_revenue` and `average_order_value` to 0 decimals, other amounts
to 2, ratios to 4, `stock_cover_days` to 1.

## Definitions chosen where practice varies

| Question | This pack | Also in use |
| --- | --- | --- |
| Do pending orders count? | Yes, everywhere. Only `net_revenue` can leave them out, with `include_pending`. | Fulfilled orders only, as accounting does. |
| Does GMV hold cancelled orders? | No; `include_cancelled` adds them. | Every order placed. |
| Is net revenue after returns? | No, only VAT and discounts are out. | Returns deducted, as in Vietnamese accounting. |
| Does the average order include VAT? | No. | Yes, as the customer pays it. |
| When does a return count? | On the day the goods come back. | In the period of the original order. |
| Is the return rate by units? | Yes. | By value, or by orders. |
| Is the cost of returned goods deducted? | No. | Yes, when goods go back to stock. |
| Which average inventory? | Opening and closing of the quarter. | Every month end, or every day. |
| Is turnover per year? | No, per quarter. | Annualized, about four times as high. |
| How many days has a quarter? | 90, the parameter `days_in_period`. | The exact 90 to 92. |
| What is sell-through measured against? | Units sold plus units left. | Units received. |
| Conversion per visit or per visitor? | Per visit, bots left out. | Per visitor. |
| What is a basket? | Units per order. | Lines per order, or the amount. |

A ratio is null when its denominator is 0 or missing. When only the numerator has no row, `return_rate` and
`inventory_turnover` are 0: nobody returned anything that month, or nothing was sold that quarter.

## Currency

Every amount has its currency in `currency_code`, and a metric adds amounts of one currency only. Nothing in
this pack converts: a project with several currencies converts them in its input (D-038).

## Checks

| Check | Severity | Finds |
| --- | --- | --- |
| `order_lines_sum_equals_order_total` | error | orders whose lines do not add up to the total |
| `order_line_without_product` | error | lines whose product is not in the list |
| `return_quantity_exceeds_sold` | error | more units returned than sold, or a return without its line |
| `return_before_order` | error | returns dated before their order |
| `opening_stock_equals_previous_closing` | error | an opening count that differs from the closing before it |
| `negative_stock` | warning | counts below 0 |

## Parity profiles

- `retail_sales`: exact, totals checked. For amounts, units and counts.
- `inventory`: one unit in the fourth decimal for ratios, totals not checked. For reports with turnover or
  another ratio.

## How to use it

- Implement a reference entity from an `in.*` contract with
  `harness.implementsReference: retail-ecommerce/orders@1` and map the columns with `harness.columnMap`.
- Name the metric of a mart column with `harness.metricRef: retail-ecommerce/net_revenue@1`. `harness verify`
  then runs the fixtures against the mart.
- A legacy report that uses another definition keeps it: parity decides, not the pack. Write the
  difference in `analysis.md` and leave the metric reference out.

## Sources

The content was written by the project: names, definitions, fixtures and notes. No industry data model was
opened or copied (D-053).
