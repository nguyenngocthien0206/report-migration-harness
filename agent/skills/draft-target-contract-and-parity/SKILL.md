---
name: draft-target-contract-and-parity
description: Draft the contract of the new mart, the parity comparison with the legacy report and the reconciliations. Use when a migration is ingestion_ready and moves to specified.
---

# Draft the target contract and the parity block

These files decide what counts as correct. A human approves them at G2, and after that you may not
change them. Write them before any mart SQL exists, so that they do not follow your implementation.

## Target contract
1. Read `analysis.md`, the `in.*` contracts, and `get_standards` for `contract`.
2. Look for the metric of each number with `search_glossary` and `get_metric`. When the rule is the same,
   put `harness.metricRef` on the column instead of writing the formula in words. When it differs, do not
   refer to it: describe the difference.
3. Write `catalog/contracts/target/mart.<domain>.<name>.odcs.yaml`: grain as primary key, unit, currency,
   tax and rounding of each measure, classification, `harness.businessTimezone`, and quality rules that a
   reader would miss.

## Parity block of `migration.yaml`
- `keys` and `measures` map legacy columns to target columns. A conversion, such as a rounding that Excel
  does, goes to `legacy_expr`.
- `cases`: at least one long period and the edges found in the analysis (first and last day of a month,
  a leap day, a region without rows). The filters of both sides must mean the same.
- Tolerances: counts are exact. Start from the profile of the pack. A tolerance needs a reason that comes
  from the data types, never from a difference that you saw.

## Reconciliations
- List the specs the harness generates (`harness recon generate` shows them).
- Write an L4 spec when finance has a control figure. The figure itself comes from the data owner; never
  type or compute one yourself.

## Done when
`harness lint` and `harness standards check` pass, and `get_migration_context` shows only the sign-off G2
as blocker. Then summarize for the owner what is new, what is an assumption, and what they have to decide.
