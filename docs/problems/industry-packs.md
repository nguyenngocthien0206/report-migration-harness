# `industry-packs`: Retail, telco and marketing migrations start from a blank page

- **Status:** open
- **Depends on:** [`semantic-layer`](semantic-layer.md), [`modeling-patterns`](modeling-patterns.md), [`reference-data`](reference-data.md)
- **SPEC:** 15.4

## Problem
Without curated metrics, fixtures with edge cases and source-system notes, each migration re-derives the same definitions and repeats the same mistakes.

## Why it matters
Packs turn domain experience into tests.

## Scope
- `retail-ecommerce`, `telco`, `marketing` complete (multi-currency, multi-timezone, D-038)
- The remaining 7 demo migrations with reference solutions and wrong-transform goldens

## Solved when
- All 8 migrations reach `verified` on the reference engine with both transform bindings
- Every pack metric passes its fixtures through both semantic bindings

## Notes
- Draft with the `pack-sme` subagent; you review every metric definition before this is marked solved.

## Log
<!-- newest first: date, what changed, what is left -->
