# `doris-starrocks-targets`: Migrations cannot target Apache Doris or StarRocks

- **Status:** open
- **Depends on:** [`platform-rendering`](platform-rendering.md)
- **SPEC:** 7, 8, 10, 31 (needs a `/change-request` for the platform list)

## Problem
Teams moving to real-time OLAP engines such as Apache Doris and StarRocks have no platform profile, function map or type map, so canonical SQL cannot be rendered or verified there.

## Why it matters
These engines are a common lakehouse serving layer, often over Iceberg or Hudi tables.

## Scope
- `platforms/doris/` and `platforms/starrocks/`: profile, function map with test vectors, type map
- Connector through the MySQL protocol (`sqlalchemy`), read-only for verification
- Physical design (SPEC 31): table models and keys, partitioning and bucketing; external catalogs for Iceberg, Hudi and Delta where the engine supports them
- Transform rendering with `plain_sql` and dbt adapters where they exist

## Solved when
- Canonical function vectors pass on both engines in Docker (images pinned)
- RET-001 verifies on both engines with the same parity result as on DuckDB
- The render golden suites for both platforms are green

## Notes
- Verify first: dbt adapter status for both, the semantics of `round` and date functions, Iceberg catalog support per version.

## Log
<!-- newest first: date, what changed, what is left -->
