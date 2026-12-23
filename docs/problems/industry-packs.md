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
- The remaining 7 demo migrations with reference solutions and wrong-transform goldens (including those of RET-002 and RET-003, moved from `parity` on 2026-12-23), run by the runner that `parity` builds

## Solved when
- All 8 migrations reach `verified` on the reference engine with both transform bindings
- Every pack metric passes its fixtures through both semantic bindings

## Notes
- Draft with the `pack-sme` subagent; you review every metric definition before this is marked solved.
- 2026-12-23 (from `semantic-layer`): once the root RET-001 mart names a `harness.metricRef`, V8 runs before V9 on every verify, so the wrong-transform goldens (for example `no_vat.yaml`) may fail at V8 first; their `expect` must allow it. V8 findings carry no Appendix D category yet (Q-085, Q-088). The `core` metrics are a draft (`draft-needs-sme-review`) until the owner reviews them.
- 2026-12-22: sources follow D-053 (Databricks industry data models only to check coverage, never opened or copied; CDM as a reference only). The three packs declare `id_prefix` RET, TEL and MKT (SPEC 15.1). The other industries and the functional areas have their own problems, which depend on this one (SPEC 15.4.1).

## Log
<!-- newest first: date, what changed, what is left -->
