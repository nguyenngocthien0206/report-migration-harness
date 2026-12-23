# Core pack

<!-- status: draft-needs-sme-review (the reference entity and metrics parts, added in 1.1.0) -->

The core pack holds the knowledge that every industry shares: generic terms, checks and parity
profiles, and a small set of transaction metrics over one generic reference entity. Industry
metrics such as retail net revenue or telco churn belong to industry packs.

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
