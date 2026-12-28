# TEL-002 · Analysis

<!-- Required sections (DOC-001): Purpose, Business rules, Workbook logic, Column mapping, Lineage, Distribution, Security, Risks and open questions, Parity diagnosis log -->

## Purpose
Which share of the subscribers left in a month, for prepaid and postpaid. An analyst runs `dbo.usp_ExportChurn` with the last day of the month and pastes the result into `Churn.xlsx`, which only draws a chart.

## Business rules

| # | Rule | Evidence | Migration consequence |
| --- | --- | --- | --- |
| 1 | The base is who is with the operator at the end of the first day of the month and recharged in the 90 days before | `legacy/usp_ExportChurn.sql` lines 13 to 22 | `is_active_at_start` (wrong transform `active_at_end`) |
| 2 | Lost is who of the base has a churn reason, or no recharge for 90 days, on the last day | lines 35 to 39 | `is_active_at_start and not is_active_at_end` (wrong transform `sixty_days`) |
| 3 | Day 90 is lost, day 89 is not | lines 18 and 38 | `< 90` for active |
| 4 | A number that moved to another operator is churn from the day of the move | `legacy/usp_LoadSubscriberDaily.sql` lines 26 to 41 | `churn_reason` of `in.telco.subscriber_daily` (wrong transform `port_outs_ignored`) |
| 5 | The rule of 90 days is the same for postpaid, who pay a bill and may never recharge | both procedures | Kept, see the risks |
| 6 | The nightly load counts recharges up to 17:00 UTC, the end of the local day | `legacy/usp_LoadSubscriberDaily.sql` lines 10 to 12 | The local date of the recharge |
| 7 | A subscriber who joins and leaves inside a month is in no base | rule 1 | Same in the mart |
| 8 | The rate is empty without a base and has 4 decimals | `legacy/usp_ExportChurn.sql` line 29 | `safe_divide` and `round` |

## Workbook logic

| Item | Location | Disposition |
| --- | --- | --- |
| Column chart of the churn rate | sheet Bao cao | `report` |
| Formulas, pivots, Power Query, VBA | none found | none |

## Column mapping

| Legacy | Target | Note |
| --- | --- | --- |
| @MonthEnd, MonthEnd | month_end_date | The mart has every complete month |
| SubscriptionType | subscription_type | the type of today, also for past months; see the risks |
| ActiveAtStart | opening_active_subscribers | rule 1 |
| ChurnedCount | churned_subscribers | rules 2 to 4 |
| ChurnRate | churn_rate | rule 8 |

## Lineage
- `BssDB.dbo.Subscriber`, `PortOut`, `Recharge` -> landing -> staging
- staging -> `in.telco.subscriber_daily`, which replaces the nightly procedure `dbo.usp_LoadSubscriberDaily` for every report that needs it (Q-119). A test compares it with the legacy table row by row.
- `in.telco.subscriber_daily` -> `in.telco.subscriber_months` -> `mart.telco.churn_monthly`

The legacy table `dbo.SubscriberDaily` itself is not loaded: the transform builds it again from the source rows, for all days at once.

## Distribution
The usage log shows 7 runs in 180 days, the last on 2026-07-01, by `telco-analyst`. The channel and the readers in the manifest are assumptions of the synthetic estate, for the owner to confirm. The delivery that replaces the file is decided before G5.

## Security
The mart holds counts only. The daily status has the key of the subscriber, its type and dates, and no phone number.

## Risks and open questions
- Postpaid customers who only pay bills look lost after 90 days (rule 5). This is how the operator reports today. Changing it is a decision about the metric, not about the migration.
- The report counts test SIMs, TEL-001 does not. The mart does as the legacy report does.
- A number that moves on the first day of a month is not in the base of that month, and it was still active at the end of the month before. No month counts it as churn, but the net additions of the pack do.
- The source has only the subscription type of today. The nightly load of the legacy table stored the type of each night, so its past months keep the old type. In the new mart a subscriber who changes from prepaid to postpaid moves to postpaid in every past month. A corrected activation or port-out date changes past months in the same way. The demo data has no such change, so the comparison with the legacy table cannot show it. The owner accepts this with G1, or asks for a source with the history of the type.
- The daily status ends on the last day with a recharge. A later day would make everybody look silent. A month without its last day gives no row.
- One recharge is enough to open a day. A load that runs shortly after midnight can publish the last day of a month, or a whole month, before its port-outs and recharges are complete. The newest month is provisional until the next load.
- One recharge with a wrong date far ahead would open months in which everybody is silent, so 100 percent churn. The quality rule `recharges_days_in_a_row` fails when more than 3 days pass without any recharge. A wrong date within 3 days passes it.
- A subscription type whose subscribers all joined after the first day has a row with an empty base and no rate. The legacy result has no row for it.
- The daily status starts on 2025-12-31, one day before the legacy table, so that January has a previous month end. Churn does not read that day.
- The oracle is `legacy/emulation.sql`, because the procedure uses a temporary table. The owner reviewed it with the problem `legacy-oracle`.

## Parity diagnosis log
- 2026-12-28 (`agent-runtime`): both cases green against the emulated procedure: `jun_2026` and `feb_2026_boundary`, 2 subscription types each.
