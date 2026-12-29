# TEL-003 · Analysis

<!-- Required sections (DOC-001): Purpose, Business rules, Workbook logic, Column mapping, Lineage, Distribution, Security, Risks and open questions, Parity diagnosis log -->

## Purpose
How much money customers top up per day and through which channel. An analyst refreshes `Nap tien theo kenh.xlsx`, whose Power Query reads `dbo.vw_ExportRechargeDaily`. The view returns UTC hours, and the workbook turns them into local days.

## Business rules

| # | Rule | Evidence | Migration consequence |
| --- | --- | --- | --- |
| 1 | One row per UTC hour and channel, although the name says daily | `legacy/vw_ExportRechargeDaily.sql` lines 7 and 15 | The key of the mart is `recharge_hour_at`, in UTC |
| 2 | A source code without a row in `RechargeChannel` is reported as `OTHER` | line 9 | `coalesce(m.channel, 'OTHER')` (wrong transform `raw_channel`) |
| 3 | The mapping has no dates | line 13 | `ref.telco.recharge_channel_map` has valid dates; today every row is valid for the whole period |
| 4 | Every recharge counts, there is no status or test flag | lines 6 to 16 | No filter in the transforms |

## Workbook logic

| Item | Location | Disposition |
| --- | --- | --- |
| Keeps the hours of the first half of 2026 | Power Query `NapTien`, step `HalfYear` | `parameter` |
| Adds 7 hours to the UTC hour | step `LocalHour` | `mart` (wrong transform `utc_day`) |
| Takes the date of the local hour | step `LocalDay` | `mart` (wrong transform `utc_day`) |
| Sum of AmountVND by local day and channel | pivot `pvtChannel` | `semantic`, `telco/recharge_amount` |
| Layout of the pivot | pivot `pvtChannel` | `report` |

## Column mapping

| Legacy | Target | Note |
| --- | --- | --- |
| RechargeHourUtc | recharge_hour_at | start of the hour, UTC |
| (RechargeDate of the workbook) | recharge_date | local date in Vietnam |
| Channel | channel | rule 2 |
| RechargeCount | recharge_count | |
| AmountVND | recharge_amount | |

## Lineage
- `BssDB.dbo.Recharge` -> landing -> `in.telco.recharges`, which adds the local date
- `BssDB.dbo.RechargeChannel` is not loaded. The steward keeps the same mapping as reference data, `ref.telco.recharge_channel_map`, signed on 2026-12-23 (Q-120).
- both -> `in.telco.recharge_channels` -> `mart.telco.recharge_hourly`

## Distribution
The usage log shows 121 runs in 180 days, the last on 2026-07-03, by `telco-analyst`. The channel and the readers in the manifest are assumptions of the synthetic estate, for the owner to confirm. The delivery that replaces the file is decided before G5.

## Security
The report has no personal data. The source has a subscriber key and no phone number. The mart holds no subscriber.

## Risks and open questions
- Both parity cases filter the legacy rows by UTC hour and the mart by local date. A wrong local date therefore shows as missing hours in one and extra hours in the other. This is on purpose.
- Vietnam has had one offset, UTC+7, without clock changes since 1975, so `+ 7 hours` and the time zone `Asia/Ho_Chi_Minh` agree.
- The grain of the metrics is the local day. A UTC hour lies in one local day only because the offset is a whole number of hours.
- The two codes without a mapping, `KIOSK9` and `GW-TEST`, stay in `OTHER`, as the owner decided for the reference data. `GW-TEST` looks like a test gateway; the legacy report counts it, and so does the mart.

## Parity diagnosis log
- 2026-12-28 (`agent-runtime`): both cases green against the emulated view: `h1_2026` (2397 rows) and `first_of_june_boundary` (11 rows).
