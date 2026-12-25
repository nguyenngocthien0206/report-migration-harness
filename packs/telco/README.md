# Telco pack

This pack holds what mobile operators' reports share: terms, metrics with fixtures, reference entities,
checks, parity profiles and notes on source systems. It builds on the core pack, whose terms (business
date, reporting currency, snapshot) and checks are not repeated here.

## What it provides

- **Glossary** (`glossary/terms.yaml`): terms on subscribers, churn, usage, recharges and number portability
  in English and Vietnamese.
- **Metrics** (`metrics/`): 9 KPIs and the 9 parts they are built from, each with at least three fixtures
  whose arithmetic is written in the file.
- **Reference entities** (`reference-contracts/`): the 5 tables the metrics and checks are written against.
- **Checks** (`checks/`): 6 rules in canonical SQL, each with examples that pass and fail.
- **Parity profiles** (`parity-profiles/`): defaults for a migration's parity spec.
- **Source-system notes** (`source-systems/`): common quirks of billing, top-up, usage and subscriber
  systems, and the questions to ask. They describe types of systems, not products.
- **Migrations**: `TEL-001` (ARPU by month), `TEL-002` (churn by subscription type) and `TEL-003`
  (recharges by hour and channel).

## Reference entities

| Entity | One row per |
| --- | --- |
| `subscribers` | subscriber, with the number prefix and the activation and port-out dates |
| `plans` | plan, with its monthly fee |
| `recharges` | successful recharge, with its reporting channel |
| `usage_daily` | subscriber and day with usage; a day without usage has no row |
| `subscriber_status_history` | month and subscriber, with three flags: active at the previous month end, at the end of the first day and at the end of the last day |

No entity has a full phone number or a name. All dates are business dates in the time zone of the report;
the project's input converts them (D-038). `recharged_at` is the only timestamp and is in UTC.

## Metrics

Metrics by day count by the date in the table. Monthly metrics have the first day of the month in
`month_start`, or in `usage_date` when they come from usage. A period without qualifying rows gives no row.

| Metric | Type | By | Definition |
| --- | --- | --- | --- |
| `active_subscribers` | simple | month | Subscribers active at the end of the month. |
| `net_adds` | simple | month | Active at the end minus active at the end of the month before. |
| `opening_active_subscribers` (part) | simple | month | Subscribers active at the end of the first day. |
| `churned_subscribers` (part) | simple | month | Active at the end of the first day and not at the end of the month. |
| `churn_rate` | ratio | month | `churned_subscribers / opening_active_subscribers` |
| `prepaid_active_subscribers` (part) | simple | month | Prepaid subscribers active at the end of the month. |
| `prepaid_postpaid_mix` | ratio | month | `prepaid_active_subscribers / active_subscribers`, the share of prepaid. |
| `usage_revenue` (part) | simple | day of usage | Charges for usage. |
| `total_voice_minutes` (part) | simple | day of usage | Voice minutes. |
| `total_data_mb` (part) | simple | day of usage | Mobile data in megabytes. |
| `active_subscriber_days` (part) | simple | day of usage | Pairs of a subscriber and a day with usage. |
| `calendar_days_in_month` (part) | simple | month | Calendar days of the month, 28 to 31. |
| `average_daily_active_subscribers` (part) | derived | month | `active_subscriber_days / calendar_days_in_month` |
| `arpu` | derived | month | Usage revenue divided by the average daily actives. |
| `mou` | derived | month | Voice minutes divided by the average daily actives. |
| `data_usage_per_subscriber` | derived | month | Megabytes divided by the average daily actives. |
| `recharge_amount` | simple | day of recharge | Amounts paid to top up. |
| `recharge_count` | simple | day of recharge | Successful recharges. |

Every metric on usage leaves test SIMs out. `arpu`, `mou` and `data_usage_per_subscriber` are computed from
the totals of the month, as total times calendar days divided by active subscriber days, never from the
rounded average. Rounding happens after aggregation: amounts, `mou` and `data_usage_per_subscriber` to 2
decimals, ratios and `average_daily_active_subscribers` to 4.

## Definitions chosen where practice varies

| Question | This pack | Also in use |
| --- | --- | --- |
| Who is active in the subscriber counts? | Not ported out, and a recharge less than 90 days ago. | 30 or 60 days, any usage, or until the account expires. |
| Do postpaid subscribers follow the same rule? | Yes. | Active as long as the contract runs. |
| Who is active in ARPU and MOU? | Who has usage on the day. | Who is active in the subscriber counts. |
| What is the ARPU denominator? | Average daily actives over all calendar days. | Average of the opening and closing base, or all users of the month; both give a lower ARPU. |
| Which revenue is in ARPU? | Usage charges. | All service revenue with fees and interconnection. |
| Where does churn start? | Active at the end of the first day. | Closing base of the month before, or the average base. |
| Is silence churn? | Yes, after 90 days without a recharge. | Only numbers that were shut down. |
| Is a port-out churn? | Yes, from the day of the port-out. | Reported apart. |
| Is one who joins and leaves within the month churn? | Only when active on the first day. | Yes, every loss counts. |
| What are net additions? | Change of the active base between two month ends. | Activations minus deactivations. |
| What is the prepaid and postpaid mix? | Share of prepaid in active subscribers. | Share of postpaid, or prepaid divided by postpaid. |
| Is a recharge revenue? | No, a payment in advance. | Shown as revenue of prepaid in some sales reports. |

Net additions start from the last day of the month before and churn from the first day of the month. A
subscriber who is lost on the first day lowers net additions and is in no churn count.

A ratio is null when its denominator is 0: `churn_rate` without an opening base, `prepaid_postpaid_mix`
without an active subscriber. The 90 days are no parameter of a metric, because the input decides who is
active before the metrics read it.

## Currency

Every amount has its currency in `currency_code`, and a metric adds amounts of one currency only. Nothing in
this pack converts: a project with several currencies converts them in its input (D-038).

## Checks

| Check | Severity | Finds |
| --- | --- | --- |
| `recharge_without_subscriber` | error | recharges whose subscriber is not in the list |
| `recharge_not_positive` | error | recharges with an amount of 0, below 0 or missing |
| `usage_outside_service_period` | error | usage before the activation or after the port-out |
| `active_after_port_out` | error | subscribers flagged active on or after the day of the port-out |
| `previous_end_equals_closing` | error | a previous month end that differs from the end of the month before |
| `unmapped_channel_share` | warning | days with too many recharges in the channel `OTHER` |

## Parity profiles

- `usage_and_recharge`: exact, totals checked. For amounts, counts, minutes and megabytes.
- `subscriber_ratios`: one unit in the fourth decimal for ratios, totals not checked. For reports with churn,
  average daily actives or another ratio.

## How to use it

- Implement a reference entity from an `in.*` contract with
  `harness.implementsReference: telco/recharges@1` and map the columns with `harness.columnMap`.
- Name the metric of a mart column with `harness.metricRef: telco/churn_rate@1`. `harness verify` then runs
  the fixtures against the mart.
- A legacy report that uses another definition keeps it: parity decides, not the pack. Write the difference
  in `analysis.md` and leave the metric reference out.

## Sources

The content was written by the project: names, definitions, fixtures and notes. No industry data model was
opened or copied (D-053).
