# MKT-001 · Analysis

<!-- Required sections (DOC-001): Purpose, Business rules, Workbook logic, Column mapping, Lineage, Distribution, Security, Risks and open questions, Parity diagnosis log -->

## Purpose
What each campaign cost and brought in a month, and the return on ad spend (ROAS). An analyst runs `dbo.usp_ExportCampaignSpendRevenue` for one month and pastes the rows into the sheet `Data` of `ROAS.xls`. Two formulas of the workbook turn dollars into VND and work out ROAS.

## Business rules

| # | Rule | Evidence | Migration consequence |
| --- | --- | --- | --- |
| 1 | Revenue goes to the last touch that has a campaign, in the 7 days up to the order | `legacy/usp_ExportCampaignSpendRevenue.sql` lines 35 to 41 | `last_campaign_touch_at >= timestamp_add('day', -7, converted_at)` (wrong transform `touch_30_days`) |
| 2 | Of two touches at the same moment the higher `TouchpointID` wins | line 41 | Same order in `int_order_touches` |
| 3 | An order that the web shop sent twice counts once, the first record | lines 24 to 26 and 43 | `message_number = 1` in `int_order_touches` |
| 4 | Drafts are hidden, paused campaigns stay | line 58 | `status <> 'DRAFT'` in the mart (wrong transform `paused_left_out`) |
| 5 | Every campaign has a row, also without spend and revenue | lines 53 to 57 | The mart crosses the months with the campaigns, and amounts are 0 |
| 6 | An order counts in the month of the order, not of the touch | lines 44 and 45 | `conversion_date` is the date of the order |

## Workbook logic

| Item | Location | Disposition |
| --- | --- | --- |
| SpendVND: spend in USD times the rate of the month in the sheet `Ty gia` | `Data!G2:G10`, `formulas[0]` | `mart` (wrong transform `previous_month_rate`) |
| ROAS: revenue divided by SpendVND, an empty cell without spend | `Data!H2:H10`, `formulas[1]` | `semantic`, `marketing/roas` |
| Rates typed by hand, one for each month | sheet `Ty gia` | Reference data, `ref.marketing.fx_rate_monthly`, signed on 2026-12-23 |

## Column mapping

| Legacy | Target | Note |
| --- | --- | --- |
| SpendMonth | report_month | |
| CampaignCode | campaign_code | |
| CampaignName | campaign_name | |
| StatusCode | status | the status of today, as in the legacy report |
| SpendUSD | spend_usd | |
| (SpendVND of the workbook) | spend | rate of the first day of the month |
| RevenueVND | attributed_revenue | rules 1 and 3 |
| (ROAS of the workbook) | roas | 4 decimals |

## Lineage
- `MktDB.dbo.AdSpendDaily` is not read. The migration loads the daily files of the ad platforms, which fill that table: files -> landing -> `in.marketing.ad_spend_daily` -> `in.marketing.campaign_spend`, which adds the status of the campaign
- `MktDB.dbo.Touchpoint` is not read either. The migration loads the web analytics API, which fills it: API -> landing -> `in.marketing.touchpoints`
- `MktDB.dbo.Campaign` -> landing -> `in.marketing.campaigns`
- `MktDB.dbo.Conversion` -> landing -> `in.marketing.conversions_raw`
- orders, touchpoints and campaigns -> `in.marketing.order_touches`, shared with MKT-002
- `ref.marketing.fx_rate_monthly` -> `in.marketing.fx_rates`
- spend, order touches, campaigns and rates -> `mart.marketing.campaign_roas_monthly`

## Distribution
The usage log shows 9 runs in 180 days, the last on 2026-07-02, by `marketing-analyst`. The channel and the readers in the manifest are assumptions of the synthetic estate, for the owner to confirm. The delivery that replaces the file is decided before G5.

## Security
The report has no personal data. `VisitorID` is a pseudonymous key that joins touches to orders. It stays in landing and staging, and no intermediate table or mart has it.

## Risks and open questions
- **Hidden spend.** The draft campaign `CP010` has 166 days of spend from January to June 2026, 8,379.82 USD in total. The legacy report hides it, and so does the mart, so the report shows less than the ad platforms charged. The reconciliation `rec.l2.marketing.campaign_roas_monthly` names the amount as a bridge. The owner should ask why a draft spends money.
- **Two lookbacks.** This report looks back 7 days, MKT-002 looks back 30. The two reports give the same order to different channels, on purpose.
- **Old status.** The status is the one of today. A campaign that becomes a draft again would disappear from past months too, as in the legacy report.
- The legacy tables have Vietnamese local time and the API has UTC. Staging turns both into UTC, and the business date is the local one. Vietnam has had one offset, UTC+7, since 1975.
- The parity check copies the six rates from the sheet `Ty gia`, not from the reference table, so that a wrong rate in the reference table shows as a difference. Every month has a parity case, except April, which the signed control figure covers.
- **Metric references.** Two columns name a pack metric and differ from it on purpose, as the owner decided on 2026-12-25. `spend` leaves out the draft campaign, which `marketing/ad_spend` counts, so its total is about 14 percent lower. `roas` is 0 with spend and no attributed revenue, as in the workbook, where `marketing/roas` gives no value. All other rows are equal, and parity compares every column with the legacy report.
- A month without a rate has no spend in VND and no ROAS, and never a partial sum. The workbook shows `#N/A` there. All six months have a rate, so a fixture of `marketing/ad_spend` checks this rule in V8 (wrong transform `missing_rate_is_zero`).

## Parity diagnosis log
- 2026-12-28 (`agent-runtime`): all five cases green against the emulated procedure: `jan_2026`, `feb_2026_boundary`, `mar_2026`, `may_2026` and `jun_2026`, 9 campaigns each.
