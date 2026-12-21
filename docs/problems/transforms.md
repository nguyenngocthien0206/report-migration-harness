# `transforms`: Transform logic is tied to one tool

- **Status:** in-progress
- **Depends on:** [`canonical-sql`](canonical-sql.md), [`ingestion`](ingestion.md)
- **SPEC:** 5.6, 7, 10, 12, 31, 32 (patterns `select`, `fact_transaction`, `fact_periodic_snapshot`)

## Problem
Writing transforms as dbt models makes dbt the platform. Transforms must be neutral specs plus canonical SQL, built identically by two bindings.

## Why it matters
This is where business logic from the legacy ends up.

## Scope
- Transform spec loader; bindings `plain_sql` and `dbt`; sandbox handling; `harness transform build`
- Patterns `select`, `fact_transaction` and `fact_periodic_snapshot`; incremental strategies with `lookback`
- `physical` block: checked by the planner, proven not to change results; per-platform rendering is in `platform-rendering`
- Transform conformance suite (equality across bindings, contracts satisfied, idempotency, incremental equals full, with and without `physical`)
- RET-001 staging and mart reference transforms in `transforms/` and `evals/reference/RET-001/`

## Solved when
- Transform conformance is green for both bindings
- The RET-001 mart builds identically with `plain_sql` and `dbt` and matches the demo's RET-001 expected answer

## Notes
- 2026-12-21 (owner approved): split. The other SPEC 32 patterns, conformed dimensions and criterion 19 moved to [`modeling-patterns`](modeling-patterns.md); SPEC 33 and criterion 20 moved to [`reference-data`](reference-data.md).

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-21: built `harness.core.transform` (compile, graph, plan, build with contract checks), the `plain_sql` and `dbt` bindings for DuckDB, `harness transform build`, `harness plan <transform>`, the RET-001 contracts and transforms and their copies in `evals/reference/RET-001/`, docs in English and Vietnamese, and the conformance suite (both bindings, incremental after `demo mutate` equal to a full rebuild, window semantics, physical, negative cases, isolation). RET-001 builds identically with both bindings and equals the demo answer. Left: rendering for cloud platforms (`platform-rendering`), the other patterns (`modeling-patterns`), reference data (`reference-data`); Q-041 to Q-043 await a SPEC decision.
