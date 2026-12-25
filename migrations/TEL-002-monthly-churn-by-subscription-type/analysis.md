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
| SubscriptionType | subscription_type | as it is today |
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
- The daily status ends on the last day with a recharge. A later day would make everybody look silent. A month without its last day gives no row.
- The daily status starts on 2025-12-31, one day before the legacy table, so that January has a previous month end. Churn does not read that day.
- The oracle is `legacy/emulation.sql`, because the procedure uses a temporary table. The owner reviewed it with the problem `legacy-oracle`.

## Parity diagnosis log
