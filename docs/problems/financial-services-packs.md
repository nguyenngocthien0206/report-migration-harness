# `financial-services-packs`: Banking, insurance and capital markets migrations start from a blank page

- **Status:** open
- **Depends on:** [`industry-packs`](industry-packs.md)
- **SPEC:** 15.4, 15.4.1, 15.5, 15.6; D-053

## Problem
Without curated metrics, fixtures with edge cases and source-system notes for these areas, each migration re-derives the same definitions and repeats the same mistakes.

## Why it matters
Regulated reports with exact amounts and period ends are among the most common migrations, and the cost of a wrong definition is high.

## Scope
- Packs, each `stable` with the content SPEC 15.4 asks of every industry and functional pack:
  - `banking` (`BNK`): deposits, loans, cards, payments, delinquency
  - `insurance` (`INS`): property and casualty and life: policies, premiums, claims, loss ratios
  - `capital-markets` (`CAP`): funds, portfolios, positions, trades, assets under management
- At least two demo migrations for two of these packs (SPEC 15.5): export object, workbook, quirks split between SQL and Excel, oracle mode; list them here in the plan.
- One more SQL Server-shaped system in `demo/generate.py` for this group, at most 10 seconds at scale 1 (SPEC 15.6).

## Solved when
- `uv run harness lint packs/<pack>` gives 0 findings for every pack above, and each is `stable` in `uv run harness packs list --json`.
- Every pack metric passes its fixtures through both semantic bindings.
- The demo migrations of this group reach `verified` on the reference engine with both transform bindings, and each quirk has a negative test.

## Notes
- Sources follow D-053: content is written by the project; the Databricks industry data models only check that nothing major is missing and are never opened or copied; CDM is a reference only, nothing copied.
- ACORD and ISO 20022 are named only until their terms are verified (D-053).
- Draft with the `pack-sme` subagent; the owner reviews every metric definition before this is marked solved.

## Log
<!-- newest first: date, what changed, what is left -->
