# `transforms`: Transform logic is tied to one tool

- **Status:** open
- **Depends on:** [`canonical-sql`](canonical-sql.md), [`ingestion`](ingestion.md)
- **SPEC:** 5.6, 31, 32, 33

## Problem
Writing transforms as dbt models makes dbt the platform. Transforms must be neutral specs plus canonical SQL, built identically by two bindings.

## Why it matters
This is where business logic from the legacy ends up.

## Scope
- Transform spec loader; bindings `plain_sql` and `dbt`; sandbox handling
- Modeling patterns (SCD2, snapshots, periodic and accumulating facts, bridge, calendar); conformed dimension registry; `physical` block rendering
- Reference data management with impact analysis (FX rates, test SIM lists found in workbooks)
- Transform conformance suite (equality across bindings, idempotency, incremental equals full)
- RET-001 staging and mart reference transforms in `transforms/` and `evals/reference/RET-001/`

## Solved when
- Transform conformance is green for both bindings
- The RET-001 mart builds identically with `plain_sql` and `dbt`
- SPEC 24 criteria 19 and 20 pass

## Log
<!-- newest first: date, what changed, what is left -->
