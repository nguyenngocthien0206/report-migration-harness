# `open-lakehouse-targets`: Migrations cannot target an open lakehouse on Iceberg, Delta or Hudi

- **Status:** open
- **Depends on:** [`platform-rendering`](platform-rendering.md)
- **SPEC:** 7, 8, 10, 31 (needs a `/change-request` for the platform list)

## Problem
Teams building their own lakehouse run Trino or Apache Spark over Iceberg, Delta Lake or Hudi tables in object storage. The harness has no profile for these engines, and `table_format` is only rendered for vendor platforms.

## Why it matters
An open lakehouse avoids lock-in, the same goal as the harness.

## Scope
- `platforms/trino/` and `platforms/spark/`: profiles, function maps with vectors, type maps
- `table_format: iceberg | delta | hudi` rendered for both, with catalog settings (REST or Hive metastore, or Glue) as abstract connections
- Local test stack in Docker (MinIO, an Iceberg REST catalog, Trino; Spark with the Delta and Hudi packages), images pinned
- Transform rendering with `plain_sql` and dbt (dbt-trino, dbt-spark)

## Solved when
- Canonical function vectors pass on Trino and Spark
- RET-001 verifies on Trino with Iceberg and on Spark with Delta, with the same parity result as on DuckDB
- The transform conformance suite gives identical outputs for the three table formats (SPEC 31)

## Notes
- Verify first: Hudi support in Trino, dbt adapter versions, licences of the images.

## Log
<!-- newest first: date, what changed, what is left -->
