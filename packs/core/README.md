<!-- packs/core/README.md - status: draft-needs-sme-review -->
# Core pack

The core pack holds the knowledge that every industry shares. It has no metrics and no reference
entities: those belong to industry packs.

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

## How industry packs use it

- Declare `depends_on: [{name: core, version: "^1.0"}]` in `pack.yaml`.
- Reuse these terms instead of redefining them in an industry glossary. (`related` links only
  terms of the same file.)
- Bind a core check to a column by mapping its input alias (`checked`) and role columns (`value`,
  `currency_code`, `timezone_name`, `day`, `series`), and override its parameters where needed.
- Start an industry parity profile from a core profile, and give a reason for any tolerance above
  zero.
