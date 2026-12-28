# MKT-002 · Analysis

<!-- Required sections (DOC-001): Purpose, Business rules, Workbook logic, Column mapping, Lineage, Distribution, Security, Risks and open questions, Parity diagnosis log -->

## Purpose
How many orders of the web shop, and how much revenue, came through each channel. An analyst pastes the rows of `dbo.vw_ExportTouchpointConversions` into `Chuyen doi theo kenh.xlsm`. A macro removes orders that are there twice and refreshes a pivot by channel.

## Business rules

| # | Rule | Evidence | Migration consequence |
| --- | --- | --- | --- |
| 1 | The channel of an order is that of the last touch in the 30 days up to the order | `legacy/vw_ExportTouchpointConversions.sql` lines 14 to 21 | The rule is in `int_order_channels` (wrong transform `any_age`) |
| 2 | A direct visit counts only when there is no other channel in the 30 days | lines 18 and 19 | `DIRECT` is the second choice (wrong transform `direct_can_win`) |
| 3 | An order without a touch in the 30 days is `UNKNOWN` | line 8 | The order stays, with that channel |
| 4 | The view has one row per record, so an order that was sent twice is there twice | line 2 | See the macro below |

## Workbook logic

| Item | Location | Disposition |
| --- | --- | --- |
| Clears the clean sheet and copies the pasted rows to it | `Module1`, operations 0 and 1 | `drop` |
| Removes the second row of an order | `Module1`, operation 2 (`RemoveDuplicates`) | `mart` (wrong transform `duplicates_kept`) |
| Refreshes the pivot | `Module1`, operation 3 | `drop` |
| Number of orders by channel | pivot `pvtChannel`, first value | `semantic`, `marketing/conversions` |
| Revenue by channel | pivot `pvtChannel`, second value | `semantic`, `marketing/conversion_revenue` |
| Layout of the pivot | pivot `pvtChannel` | `report` |

## Column mapping

| Legacy | Target | Note |
| --- | --- | --- |
| OrderID | order_id | one row per order |
| ConversionDate | conversion_date | local date in Vietnam |
| Channel | channel | rules 1 to 3 |
| RevenueVND | revenue | |

## Lineage
- `MktDB.dbo.Touchpoint` is not read. The migration loads the web analytics API, which fills it: API -> landing -> `in.marketing.touchpoints`
- `MktDB.dbo.Conversion` -> landing -> `in.marketing.conversions_raw`
- both -> `in.marketing.order_touches`, shared with MKT-001 -> `in.marketing.order_channels`, which has the 30 days
- `in.marketing.order_channels` -> `mart.marketing.order_channels`, one row per order, for parity and for questions about an order
- `in.marketing.order_channels` -> `mart.marketing.channel_conversions_daily`, by day and channel, for the pivot and the metrics

## Distribution
The usage log shows 16 runs in 180 days, the last on 2026-07-02, by `marketing-analyst`. The channel and the readers in the manifest are assumptions of the synthetic estate, for the owner to confirm. The delivery that replaces the file is decided before G5.

## Security
The report has no personal data. `VisitorID` is a pseudonymous key that joins touches to orders. It stays in landing and staging, and no intermediate table or mart has it.

## Risks and open questions
- **Orders that are there twice.** 20 of the 420 orders have two records, and both are equal in every column of the view. The manifest declares that the oracle keeps one row per `OrderID`, as the owner decided on 2026-12-25 (Q-122). The harness stops when the records of an order differ, because nobody could say then which one the macro keeps.
- **Two lookbacks.** This report looks back 30 days, MKT-001 looks back 7. The two reports give the same order to different channels, on purpose. The pack default of 7 days belongs to `marketing/attributed_revenue`, which this report does not use.
- The legacy tables have Vietnamese local time and the API has UTC. Staging turns both into UTC, and the business date is the local one. Vietnam has had one offset, UTC+7, since 1975.

## Parity diagnosis log
- 2026-12-28 (`agent-runtime`): both cases green against the emulated view: `h1_2026` (420 orders) and `feb_boundary` (71 orders).
