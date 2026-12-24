<!-- status: draft-needs-sme-review -->
# Warehouse and stock counts

Generic notes on the systems that usually feed `inventory_snapshots`, `products` and `stores`. They describe types of systems, not products. Treat every point as a question to ask about the source at hand, not as a fact about it.

## Types of systems

| Type | What it holds | Feeds |
| --- | --- | --- |
| Warehouse management | receipts, moves, picks and stock per location | `inventory_snapshots` |
| Stock ledger of the business system | every stock movement with its value | `inventory_snapshots` |
| Periodic stock table | the stock on fixed days, such as every month end | `inventory_snapshots` |
| Counting sheets | results of physical counts, often in spreadsheets | corrections of the stock |
| Product and store lists | codes, categories, costs, opening and closing dates | `products`, `stores` |

`inventory_snapshots` has one row per quarter, store and product. A source with one row per count date is turned around: the count of the day before the quarter gives the opening, the count of the last day gives the closing.

## Common quirks

| Quirk | What goes wrong | What to do |
| --- | --- | --- |
| No row is written when the stock is 0 | a missing count cannot be told from a count that failed | agree that missing means 0, and check the number of rows per count date |
| The table holds every month end, the report needs two of them | averaging all month ends gives another turnover | read only the opening and closing days of the quarter |
| The opening is read on the first day of the quarter | the sales of that day are missing from the opening | use the day before; see `opening_stock_equals_previous_closing` |
| Counts are corrected after the period is closed | the closing of one quarter differs from the opening of the next | load both quarters again |
| Stock goes below 0 | the value of the stock is too low | see `negative_stock`; correct it at the source |
| The product list has only today's cost | cost of goods sold of past periods changes with each new cost | keep the cost on the line or a history; write in the contract which cost is used |
| Cost is a moving average with many decimals | totals differ by rounding | round once, after the sum |
| Goods in transit belong to no store, or to two | the total stock is too low or too high | ask how a transfer is booked at the end of the period |
| Goods on consignment are in the store and not owned | the value of the stock is too high | leave them out, or give them cost 0 |
| Stock is kept in packs and sold in pieces | sold and stocked units cannot be compared | convert to the unit of sale before loading |
| A closed store keeps stock, and vanishes from the store list | an inner join drops its stock | keep closed stores in `stores` with their `closed_date` |
| A store code is used again after a move | two stores share one history | give each its own code in staging |

## Questions for the owner of the system

1. On which days is the stock stored, and at what time of the day?
2. Does a missing row mean 0, or not counted?
3. Which cost is it: at the time, moving average, standard or today's? Does it include VAT or transport?
4. Are goods in transit, reserved, damaged or on consignment part of the quantity?
5. Can a count change after it was stored, and who changes it?
6. When is a store closed: on its last day of sale, or when it is empty?
