# Marketing pack

This pack holds what reports on advertising share: terms, metrics with fixtures, reference entities, checks,
a parity profile and notes on source systems. It builds on the core pack, whose terms (business date, exchange
rate, reporting currency) and checks are not repeated here.

## What it provides

- **Glossary** (`glossary/terms.yaml`): terms on spend, campaigns, touches, attribution and conversions in
  English and Vietnamese.
- **Metrics** (`metrics/`): 11 KPIs and 3 metrics they are built from or compared with, each with at least
  three fixtures whose arithmetic is written in the file.
- **Reference entities** (`reference-contracts/`): the 5 tables the metrics and checks are written against.
- **Checks** (`checks/`): 7 rules in canonical SQL, each with examples that pass and fail.
- **Parity profile** (`parity-profiles/`): defaults for a migration's parity spec.
- **Source-system notes** (`source-systems/`): common quirks of ad platform exports, web analytics and shop
  orders, and the questions to ask. They describe types of systems, not products.
- **Migrations**: `MKT-001` (campaign spend, revenue and ROAS by month) and `MKT-002` (orders and revenue by
  channel).

## Reference entities

| Entity | One row per |
| --- | --- |
| `campaigns` | campaign, with its channel and its status of today |
| `ad_spend_daily` | campaign and day with activity on an ad platform |
| `touchpoints` | visit of a visitor to the shop, from a campaign or without one |
| `conversions` | order of the web shop, with the last campaign touch before it |
| `fx_rates` | date, pair of currencies and type of rate |

Times are in UTC. `conversion_date` is the business date in the time zone of the report; the project's input
converts it (D-038). `spend_date` is the day the platform reports, in the time zone of the ad account.
`visitor_id` stands for the device of a person: it is optional in `conversions` and does not belong in a mart.

## Metrics

Metrics by day count by the date in the table. Monthly metrics have the first day of the month in
`period_start`. A period without qualifying rows gives no row.

| Metric | Type | By | Definition |
| --- | --- | --- | --- |
| `ad_spend` | simple | day of spend | What the platforms charge for showing ads, in VND. |
| `impressions` | simple | day of spend | Number of times ads were shown. |
| `clicks` | simple | day of spend | Number of clicks on ads. |
| `ctr` | ratio | day of spend | `clicks / impressions` |
| `cpc` | ratio | day of spend | `ad_spend / clicks` |
| `cpm` | derived | day of spend | `ad_spend * 1000 / impressions` |
| `conversions` | simple | day of order | Orders of the web shop, with or without a campaign. |
| `conversion_revenue` (part) | simple | day of order | Value of all orders, in VND. |
| `attributed_revenue` | simple | day of order | Value of the orders with a last campaign touch in the lookback, in VND. |
| `attributed_conversions` (part) | simple | day of order | Number of the same orders. |
| `new_customers` (part) | simple | day of order | Orders that are the first order of their customer. |
| `cpa` | ratio | month | `ad_spend / attributed_conversions` |
| `roas` | ratio | month | `attributed_revenue / ad_spend` |
| `cac` | ratio | month | `ad_spend / new_customers` |

Rounding happens after the sum: amounts and costs to 2 decimals, `ctr` and `roas` to 4. A ratio of several
campaigns, days or months is computed again from the totals, never as an average of ratios.

A ratio is null when its denominator is 0 or one of its parts has no row for the period. This also holds for
`roas` in a month with spend and no attributed revenue: the metric gives null, not 0.

## Attribution

`conversions` stores the last campaign touch of every order, however old it is. `attributed_revenue` and
`attributed_conversions` then keep the orders whose touch is at most `lookback_days` old (7 by default). The
limit is exact time: a touch exactly 7 times 24 hours before the order counts, one a minute older does not. Set
the parameter to the same value in both metrics, or `cpa` and `roas` speak of different orders.

The check `last_touch_equals_touchpoints` finds the last campaign touch again from `touchpoints`.

## Currency

Ad spend is often billed in USD and revenue earned in VND. The money metrics therefore convert through
`fx_rates` (D-038):

- An amount is multiplied by the rate of its currency to VND, of the type `FIRST_DAY`, dated the first day of the
  month in which the amount falls. The daily rates and the rate of another month are not used.
- An amount in VND stays as it is and needs no rate.
- A period with one amount that has no rate gives null, never the sum of the others. Every ratio on it is null
  too.

The check `spend_without_rate` names the months and currencies that wait for a rate.

## Definitions chosen where practice varies

| Question | This pack | Also in use |
| --- | --- | --- |
| Which touch gets the order? | The last one from a campaign, for the whole order. | The first one, or all of them with a share each. |
| Does a direct visit win? | No, it is ignored. | Yes, the last visit counts whatever it is, and fewer orders have a campaign. |
| How old may the touch be? | 7 days, in exact time (`lookback_days`). | 28 or 30 days, or whole dates; both give more orders to campaigns. |
| Does an ad count that was only seen? | No. | Yes, in the reports of many ad platforms. |
| Which orders are in CPA? | Those with a last campaign touch in the lookback. | All orders, which gives a lower cost. |
| Which customers are in CAC? | All new customers, with or without a campaign. | Only those with a campaign touch, which gives a higher cost. |
| Which cost is in CPA, ROAS and CAC? | What the ad platforms charge. | Also agency fees, content, tools and salaries. |
| Who is a new customer? | Who places the first order in the shop; unknown is not new. | Also who comes back after a year or more. |
| Which exchange rate is used? | That of the first day of the month. | That of the day, the average of the month, or that of the invoice. |
| Which revenue is it? | The value at the moment of the order. | After cancellations and returns. |
| Which status must a campaign have? | Any; a paused campaign keeps its spend and orders. | Only campaigns that are active today. |
| Which month has an order? | That of the order. | That of the click, so that spend and orders stand side by side. |

## Checks

| Check | Severity | Finds |
| --- | --- | --- |
| `last_touch_equals_touchpoints` | error | orders whose stored last campaign touch is not the one in the touchpoints |
| `last_touch_after_conversion` | error | orders with a last campaign touch later than the order |
| `order_appears_twice` | error | orders with more than one row |
| `rate_appears_twice` | error | days and currencies with more than one rate of a type, which double the amounts |
| `spend_without_rate` | error | months and currencies with spend and no exchange rate |
| `spend_without_campaign` | error | spend whose campaign is not in the list |
| `clicks_above_impressions` | warning | days and campaigns with more clicks than impressions |

## Parity profile

- `campaign_performance`: one unit in the fourth decimal for ratios, totals not checked. Amounts with 2 decimals
  and counts still have to be equal. A report without a ratio sets `fail_on_total` to true in its manifest.

## How to use it

- Implement a reference entity from an `in.*` contract with
  `harness.implementsReference: marketing/conversions@1` and map the columns with `harness.columnMap`. A source
  that has one currency maps it as a constant: `currency_code: {const: USD}`.
- Name the metric of a mart column with `harness.metricRef: marketing/roas@1`. `harness verify` then runs the
  fixtures against the mart.
- A legacy report that uses another definition keeps it: parity decides, not the pack. Write the difference in
  `analysis.md` and leave the metric reference out.

## Sources

The content was written by the project: names, definitions, fixtures and notes. No industry data model was
opened or copied (D-053). All amounts, rates and campaign codes in the fixtures are invented.
