<!-- status: draft-needs-sme-review -->
# Order and web shop systems

Generic notes on the systems that usually feed `orders`, `order_lines`, `returns` and `web_sessions`. They describe types of systems, not products. Treat every point as a question to ask about the source at hand, not as a fact about it.

## Types of systems

| Type | What it holds | Feeds |
| --- | --- | --- |
| Till system in the stores (POS) | receipts, lines, payments, returns at the counter | `orders`, `order_lines`, `returns` |
| Order management | orders of every channel, their status, shipments, cancellations | `orders`, `order_lines`, `returns` |
| Web shop | carts, web orders, customer accounts, vouchers | `orders`, `order_lines`, `customers` |
| Web analytics | visits, pages, events | `web_sessions` |

One order often exists in two of them. Choose one system per channel as the source of orders, and use the others for reconciliation only.

## Common quirks

| Quirk | What goes wrong | What to do |
| --- | --- | --- |
| Tills sell without a network and send receipts later | the sales of a day grow for some days after it | load with a lookback window; state the cut-off time of the report |
| The till writes local time, the web shop writes UTC | orders around midnight fall on another day or month | declare the time zone of each source; convert once, in staging |
| Status codes differ per system and change over time | cancelled orders counted, or pending ones lost | decode to `fulfilled`, `pending`, `cancelled`; fail on an unknown code |
| An order is cancelled days after it was placed | past figures change | agree whether a closed month is restated |
| Rows are deleted softly, or physically | deleted orders stay in the target | keep the flag; compare keys when rows are deleted physically |
| Test orders and orders of employees sit in the real data | revenue is too high | ask for the test customers and stores; keep the list as reference data |
| Returns are orders with negative amounts | units and revenue are netted on the wrong date | split them into `returns` with positive values and their own date |
| An exchange is a return plus a new order | both the return rate and the sales rise | agree on the rule; do not hide it in the SQL |
| A return without a receipt has no order | it cannot be matched to a line | see the check `return_quantity_exceeds_sold` |
| Discounts and delivery fees are on the order, not on the lines | lines do not add up to the order | allocate them, or give them a line; see `order_lines_sum_equals_order_total` |
| Prices include VAT in one system and exclude it in another | amounts differ by the tax rate | find out per column; store the rate with the row |
| All walk-in customers share one customer number | one "customer" with thousands of orders | map that number to null |
| Codes are padded with spaces or differ in letter case | joins lose rows | trim in staging; see `order_line_without_product` |
| A combo is sold as one line and shipped as several | units differ between sales and stock | choose the unit of the report and write it in the contract |
| The analytics tool misses visitors who refuse tracking and marks bots late | visits and conversion move without a real change | never expect web orders and tracked orders to be equal; note changes of the tool |

## Questions for the owner of the system

1. Which date is the order date: placed, paid, shipped or delivered?
2. Which statuses count as a sale in the report that people trust today?
3. Can a past order still change, and for how long?
4. Do the amounts include VAT, discounts and delivery?
5. How is a partial return written, and does it name the order line?
6. Which orders, customers and stores are for testing?
