# `ingestion`: Data cannot be moved into the new platform without picking a tool

- **Status:** open
- **Depends on:** [`canonical-sql`](canonical-sql.md), [`legacy-estate`](legacy-estate.md)
- **SPEC:** 5.5, 13, 30, 35 (secrets)

## Problem
Ingestion is usually written directly in one tool (Copy job, Lakeflow Connect, dlt). The spec must stay neutral and be proven by two executable bindings.

## Why it matters
Ingestion is where most vendor lock-in starts.

## Scope
- `harness discover`; ingestion planner (`harness plan`)
- Bindings by source type: database `sql_copy` + `dlt`; file `file_copy` + `dlt` filesystem; api `http_copy` + `dlt` rest_api; stream stubs
- Secrets binding `env`; secret references in connections; SEC-003 tests
- Ingestion conformance suite
- Reference specs and contracts for the RET-001 system tables

## Solved when
- `uv run pytest tests/conformance/ingestion` is green for every source type with both bindings, including the incremental run after `harness demo mutate`
- `harness plan` reports native or fallback choices per platform from the profiles
- SPEC 24 criterion 18 passes

## Log
<!-- newest first: date, what changed, what is left -->
