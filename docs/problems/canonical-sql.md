# `canonical-sql`: Agents would write vendor SQL that only runs on one platform

- **Status:** open
- **Depends on:** [`skeleton`](skeleton.md)
- **SPEC:** 7, 8

## Problem
If an agent writes Snowflake or Databricks SQL, the migration is locked to that platform and reviewers must know every dialect.

## Why it matters
One dialect with fixed semantics is the core of neutrality.

## Scope
- `platforms/_canonical/functions.yaml` with semantics and test vectors (round half away from zero, ISO weeks, UTC storage, D-038)
- `harness.core.sql`: parse, validate (NEU-002), alias rewriting through the AST, translate
- Profiles, type maps and function overrides for duckdb, databricks, fabric, snowflake, bigquery, clickhouse
- `harness sql check|render`; SQL conformance suite

## Solved when
- `uv run pytest tests/conformance/sql` is green: vectors executed on the reference engine, golden translations for the other five platforms
- A canonical file using a vendor function fails NEU-002 with a hint suggesting the canonical function

## Notes
- The function catalog is reviewed by you before this problem is marked solved.

## Log
<!-- newest first: date, what changed, what is left -->
