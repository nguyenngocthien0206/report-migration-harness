# Core pack

<!-- status: draft-needs-sme-review (the calendar part, added in 1.2.0) -->

The core pack holds the knowledge that every industry shares: generic terms, checks and parity
profiles, a date dimension, and a small set of transaction metrics over one generic reference
entity. Industry metrics such as retail net revenue or telco churn belong to industry packs.

## What it provides

- **Glossary** (`glossary/terms.yaml`): generic data and reporting terms in English and
  Vietnamese, such as business date, business timezone, reporting currency, grain, tolerance,
  parity and reconciliation break.
- **Checks** (`checks/`): data quality checks written in canonical SQL. Each one returns the rows
  that break it and ships examples that pass and fail.
  - `non_negative`: a value below zero. A null is not a violation.
  - `expected_currency`: a currency code other than the parameter `currency` (default `VND`). A
    null is a violation.
  - `expected_timezone`: a time zone name other than the parameter `timezone` (default
    `Asia/Ho_Chi_Minh`). A null is a violation.
  - `date_continuity`: a missing day between two days of the same daily series. It is a warning,
    because some series skip days for a real reason.
- **Parity profiles** (`parity-profiles/`): defaults for a migration's parity spec.
  - `default`: exact, text trimmed.
  - `counts`: exact, totals checked.
  - `financial_amounts`: at most one smallest currency unit per amount, totals checked.

Defaults follow D-038: reporting currency VND and business timezone `Asia/Ho_Chi_Minh`. Both are
parameters, never fixed values. The core pack never sets a report's business timezone: the
report's output contract declares it.

## Metrics

The metrics read the reference entity `transactions` (`reference-contracts/transactions.odcs.yaml`):
one row per sale or refund, with a business date, a positive amount already in the reporting
currency, a status (`completed`, `pending`, `cancelled`), a soft-delete flag and an optional
customer. All metrics are daily by `transaction_date`; a day without qualifying rows gives no row.
Each metric has at least three fixtures in `metrics/fixtures/<id>/`: a normal case, a boundary and
an edge case.

| Metric | Type | Definition |
| --- | --- | --- |
| `gross_sales_amount` | simple | Sum of completed sales that are not deleted. |
| `refund_amount` | simple | Sum of completed refunds that are not deleted, on the refund's own date. |
| `paying_customers` | simple | Distinct customers with a completed sale; anonymous sales are not counted. Not additive over days. |
| `sales_per_paying_customer` | ratio | `gross_sales_amount / paying_customers`; null when there is no paying customer. |
| `net_sales_amount` | derived | `gross_sales_amount - refund_amount`, a missing part counting as 0; negative on a refund-only day. |
| `gross_sales_amount_7d` | cumulative | `gross_sales_amount` over the day and the six calendar days before it. |

Pending transactions are excluded by default; the parameter `include_pending` adds them. Amounts
round to 2 decimals after aggregation. The metrics never convert currencies or time zones: the
project's input contract delivers business dates and one reporting currency (D-038).

## Calendar

The reference entity `calendar` (`reference-contracts/calendar.odcs.yaml`) is the date dimension for
reports by month, quarter, week or fiscal period: one row per day, joined on the business date. A
project declares a transform with `pattern: calendar` and writes no SQL; the harness generates it
from these fields:

| Field | Meaning |
| --- | --- |
| `start`, `end` | First and last day, both included. |
| `fiscal_year_start_month` | Month in which the fiscal year starts, 1 to 12; 1 makes it the calendar year. |
| `week_start` | `monday` or `sunday`; it changes `week_start_date` only. |
| `holidays_ref` | Contract of the project's holiday list, shaped like `holidays`. |

- A fiscal year is named by the calendar year in which it ends: with start month 4, 2026-04-01 is in
  fiscal year 2027.
- `iso_year`, `iso_week` and `day_of_week` (1 is Monday, 7 is Sunday) follow ISO 8601, whatever
  `week_start` is.
- The weekend is Saturday and Sunday. There is no working-day column.
- `is_holiday` is false and `holiday_name` is null on a day that is not in the holiday list.

The pack ships no holiday dates. The project keeps them as reference data in the shape of `holidays`
(`reference-contracts/holidays.odcs.yaml`): one row per day, even when two holidays fall on it. An
empty list is valid.

## How industry packs use it

- Declare `depends_on: [{name: core, version: "^1.0"}]` in `pack.yaml`.
- Reuse these terms instead of redefining them in an industry glossary. (`related` links only
  terms of the same file.)
- Bind a core check to a column by mapping its input alias (`checked`) and role columns (`value`,
  `currency_code`, `timezone_name`, `day`, `series`), and override its parameters where needed.
- Start an industry parity profile from a core profile, and give a reason for any tolerance above
  zero.
- Reference a core metric from a mart contract with `harness.metricRef: core/<metric>@1`, after
  mapping the mart's inputs onto `transactions` with `harness.columnMap`.
