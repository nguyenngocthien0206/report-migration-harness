# `canonical-sql`: Agents would write vendor SQL that only runs on one platform

- **Status:** in-progress
- **Depends on:** [`skeleton`](skeleton.md)
- **SPEC:** 7, 8

## Problem
If an agent writes Snowflake or Databricks SQL, the migration is locked to that platform and reviewers must know every dialect.

## Why it matters
One dialect with fixed semantics is the core of neutrality.

## Scope
- `platforms/_canonical/functions.yaml` with semantics and test vectors (round half away from zero, ISO weeks, UTC storage, D-038), including `to_local` and `to_utc` (D-047)
- `harness.core.sql`: parse, validate (NEU-002), alias rewriting through the AST, translate
- The reserved parameter `:business_timezone`: its value comes from `harness.businessTimezone` of the output contract and is written into the rendered SQL as a literal (D-047)
- Profiles, type maps and function overrides for duckdb, databricks, fabric, snowflake, bigquery, clickhouse
- `harness sql check|render`; SQL conformance suite

## Solved when
- `uv run pytest tests/conformance/sql` is green: vectors executed on the reference engine, golden translations for the other five platforms
- A canonical file using a vendor function fails NEU-002 with a hint suggesting the canonical function
- A mart whose SQL uses `:business_timezone` while its output contract declares no `harness.businessTimezone` fails `harness sql check`; the rendered SQL holds the declared zone as a literal

## Notes
- The function catalog is reviewed by you before this problem is marked solved.

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-18: plan approved; status in-progress.
- 2026-12-18: change request D-047 added `to_utc` and `:business_timezone` to the scope.
