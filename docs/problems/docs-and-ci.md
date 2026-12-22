# `docs-and-ci`: The harness is hard to learn and easy to break

- **Status:** open
- **Depends on:** [`operations`](operations.md), [`evals`](evals.md)
- **SPEC:** 19, 23, 38

## Problem
Docs, CLI reference, data dictionary site and CI workflows must be complete and generated where possible.

## Why it matters
A tool nobody can learn is a tool nobody uses.

## Scope
- All workflows in SPEC 19; complete bilingual docs; generated CLI reference; coverage targets
- `harness docs build` data dictionary site
- `docs/COVERAGE.md` re-checked: every Full or Render row has a passing test reference
- Standards plugins for NEU-004 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- All SPEC 24 criteria pass on a clean clone
- SPEC 24 criteria 11 and 24 pass

## Log
<!-- newest first: date, what changed, what is left -->
