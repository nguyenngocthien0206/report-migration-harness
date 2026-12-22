# `platform-rendering`: The harness only proves itself on the reference engine

- **Status:** open
- **Depends on:** [`ingestion`](ingestion.md), [`orchestration`](orchestration.md), [`access-and-privacy`](access-and-privacy.md)
- **SPEC:** 8, 31, 35, 36

## Problem
Native ingestion, infrastructure and retention must render correctly for real platforms, even without a cloud sandbox (D-036).

## Why it matters
Neutral is only credible if the renders are right.

## Scope
- Native ingestion renders: `lakeflow_connect`, `fabric_copy_job`; stubs for the others
- Infrastructure resource specs: `local` (full) and `terraform` (render); retention-class renderers and legal holds
- CI render and compile matrix for all platforms; native artifact formats cited with dates in `docs/REFERENCES.md`
- Standards plugins for PHY-001 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- `harness render --platform databricks|fabric` validates for ingestion, transform, orchestration and policy
- The render golden suites are green
- SPEC 24 criteria 5 and 22 pass

## Notes
- Native renderers stay `render_only` (Q-007 deferred). Verification checkpoint Q-006 is answered here.

## Log
<!-- newest first: date, what changed, what is left -->
