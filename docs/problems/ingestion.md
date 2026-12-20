# `ingestion`: Data cannot be moved into the new platform without picking a tool

- **Status:** solved
- **Depends on:** [`canonical-sql`](canonical-sql.md), [`legacy-estate`](legacy-estate.md)
- **SPEC:** 5.5, 13, 30, 31 (landing contracts), 35 (secrets)

## Problem
Ingestion is usually written directly in one tool (Copy job, Lakeflow Connect, dlt). The spec must stay neutral and be proven by two executable bindings.

## Why it matters
Ingestion is where most vendor lock-in starts.

## Scope
- `harness discover`; ingestion planner (`harness plan`), which also reports the `harness.physical` items of a landing contract that a platform does not support (D-051). Rendering them belongs to `platform-rendering`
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
- 2026-12-20: built and tested; marked solved by the owner.
  - Commands `harness discover`, `harness plan` and `harness ingest run`. Bindings `sql_copy`, `file_copy`, `http_copy` and `dlt`, connector `duckdb`, L0 of one run, `ingestion` and `physical` in all six platform profiles, real contracts and specs for the three demo sources.
  - By hand on SQL Server 2019 with ODBC driver 18 in temporary containers, both bindings: 2340 rows, 28 after `harness demo mutate`, then 0, with equal landing tables and L0 green. Wrong password and closed port: exit 3 without the password. A table with `datetimeoffset`, `datetime2(7)`, `money`, `float`, `uniqueidentifier`, `decimal(38,10)`, `time` and `xml` landed the same; this showed that drivers write a GUID differently, which is fixed.
  - The first review blocked it: two ways to lose data with a green L0 (a JSON field missing on the first page, a dropped landing table), and six major findings. All 14 findings are fixed, with regression tests in `tests/conformance/ingestion/test_nothing_lost.py`.
  - The second review passed it with four more major findings, also fixed: duplicates with `append` in the second run after a new column, a time without an offset among others from an API, a red L0 for cursors finer than a microsecond, and no way to load ordinary floats.
  - After the fixes of the first review the check on SQL Server 2019 was repeated, with the same numbers. A `datetime` cursor was new: SQL Server keeps `.003` as `.00333`, so the last row was missed until the value was cast. Both bindings do that now. After the second review, a table with a `datetimeoffset` column and a `datetime2(7)` cursor landed 2340 rows and then 0, with L0 green in both bindings.
  - Left: see "Known gaps" of `PROGRESS.md`.
- 2026-12-20: change request D-051 adds `harness.physical` on landing contracts to the planner.
