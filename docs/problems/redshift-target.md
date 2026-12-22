# `redshift-target`: Migrations cannot target Amazon Redshift

- **Status:** open
- **Depends on:** [`platform-rendering`](platform-rendering.md)
- **SPEC:** 7, 8, 10, 31 (needs a `/change-request` for the platform list)

## Problem
Amazon Redshift is a common warehouse target, but there is no profile, function map or type map for it.

## Why it matters
AWS estates often land on Redshift, alone or with Iceberg tables in S3.

## Scope
- `platforms/redshift/`: profile, function map with vectors, type map
- Physical design: distribution and sort keys; external Iceberg tables through Spectrum where supported
- Transform rendering with `plain_sql` and dbt-redshift; `render_only` without a cloud sandbox (D-036)

## Solved when
- The render golden suite for Redshift is green
- Canonical function vectors are documented with sources for every function; those that need a live engine are open questions

## Notes
- No local Redshift exists, so like Databricks and Fabric it stays `render_only` until a sandbox is decided (Q-007).

## Log
<!-- newest first: date, what changed, what is left -->
