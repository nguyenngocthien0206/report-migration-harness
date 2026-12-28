# TEL-001 · Analysis

<!-- Required sections (DOC-001): Purpose, Business rules, Workbook logic, Column mapping, Lineage, Distribution, Security, Risks and open questions, Parity diagnosis log -->

## Purpose
Average revenue per user by month. An analyst pastes the result of `dbo.vw_ExportArpu` into `ARPU.xlsx`. A pivot hides the test SIMs and divides revenue by the average number of daily active subscribers.

## Business rules

| # | Rule | Evidence | Migration consequence |
| --- | --- | --- | --- |
| 1 | A row of usage is one active subscriber on one day | `legacy/vw_ExportArpu.sql` line 10 | `active_subscriber_days` counts rows |
| 2 | The average divides by the calendar days of the month, also days without any usage | lines 10 and 14 | 28 days for February 2026 (wrong transform `monthly_users`) |
| 3 | The report splits by the first 6 digits of the phone number of today | lines 15 and 18 | `msisdn_prefix` of `in.telco.subscribers` |
| 4 | Usage without a subscriber is lost in the inner join | line 18 | The staging has none; `in.telco.usage_days` requires a prefix, so such a row fails V5b and V6 instead of leaving without a trace |
| 5 | The average is rounded to 4 decimals, the revenue is not rounded | lines 8 and 10 | Same in the mart |

## Workbook logic

| Item | Location | Disposition |
| --- | --- | --- |
| `RevenueKVND = RevenueVND / 1000` | sheet Data, E2:E31 | `mart`, column `revenue_thousand_vnd` (wrong transform `plain_vnd`) |
| The pivot shows 3 of 5 prefixes; the sheet `SIM test` lists the two others, 840098 and 840099 | pivot `pvtArpu`, filter MsisdnPrefix | `refdata`, `ref.telco.test_sim_prefix` (wrong transform `test_sims_included`) |
| `ARPU = RevenueKVND / AvgDailyActives`, over the sums of a month | pivot `pvtArpu`, calculated field | `semantic`, `telco/arpu` |
| Sums of revenue and of average actives | pivot `pvtArpu`, values | `semantic` |
| Layout of the pivot | pivot `pvtArpu` | `report` |

## Column mapping

| Legacy | Target | Note |
| --- | --- | --- |
| ReportMonth | report_month | |
| MsisdnPrefix | msisdn_prefix | without the test SIMs |
| RevenueVND | revenue | in VND, metric `telco/usage_revenue` |
| RevenueKVND of the workbook | revenue_thousand_vnd | compared with `RevenueVND * 0.001` |
| AvgDailyActives | average_daily_active_subscribers | rules 1, 2 and 5 |
| ARPU of the workbook | arpu | in VND, not in thousand VND |

## Lineage
- `BssDB.dbo.UsageDaily`, `Subscriber` -> landing -> `in.telco.usage`, `in.telco.subscribers`
- both and `ref.telco.test_sim_prefix` -> `in.telco.usage_days` -> `mart.telco.arpu_monthly`

## Distribution
The usage log shows 12 runs in 180 days, the last on 2026-07-01, by `telco-analyst`. The channel and the readers in the manifest are assumptions of the synthetic estate, for the owner to confirm. The delivery that replaces the file is decided before G5.

## Security
The phone number is personal data. The landing table has it, tagged with `harness.personalData`; staging keeps the first 6 digits only, and a test checks that no full number comes after landing. The mart holds no subscriber.

## Risks and open questions
- The mart computes ARPU from the exact sums. The workbook divides by averages that the view already rounded to 4 decimals, so the last digits can differ. ARPU is no parity measure for this reason: its two parts are.
- The pivot adds the averages of the prefixes up. The metric gives the same total for a month, because every prefix divides by the same number of days.
- `telco/arpu` is revenue from usage only. Monthly fees, bundles and interconnection are not in the source of this report.
- "Active" here means usage on that day. TEL-002 calls a subscriber active after a recharge in the last 90 days. The two numbers are not comparable.
- A new test prefix needs a new row in the reference data. Until then its usage counts as revenue, as in the legacy report.

## Parity diagnosis log
- 2026-12-28 (`agent-runtime`): both cases green against the emulated view: `h1_2026` (18 rows) and `feb_boundary` (3 rows).
