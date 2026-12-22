# `postgres-mysql-sources`: Logic hidden in PostgreSQL and MySQL views and routines is invisible

- **Status:** open
- **Depends on:** [`legacy-oracle`](legacy-oracle.md), [`legacy-sql-extraction`](legacy-sql-extraction.md)
- **SPEC:** 5.3, 5.4, 6.1, 6.2, 6.6, 10 (needs a `/change-request`, see Notes)

## Problem
Only SQL Server objects can be inventoried, extracted and run as an oracle. Many legacy reports read PostgreSQL or MySQL (and MariaDB) views, functions and procedures.

## Why it matters
An estate on PostgreSQL or MySQL cannot be migrated with evidence today.

## Scope
- Extractors `postgres_object` and `mysql_object`: catalog from `pg_catalog` / `information_schema`, definitions of views, functions and procedures (PL/pgSQL, MySQL routines), parameters, result sets, procedural features, reads, writes and the upstream chain
- Usage: `pg_stat_statements` and `pg_stat_user_functions` (PostgreSQL), `performance_schema` digests (MySQL); missing permissions degrade the scan with a warning
- Oracle: `live` on a read-only connection; `emulated` through the dialect-neutral oracle layer, with a correction set per dialect and vector tests
- A small synthetic estate per engine (Docker images pinned in `demo/images.lock`), at least two export objects each, one with procedural features
- Standards: LGC-001 and LGC-002 hold for the new tools

## Solved when
- `harness inventory scan --source postgres|mysql` on the synthetic estates gives golden inventories
- Golden bundles for every export object match
- `live` and `emulated` oracle outputs are identical for every case
- `harness lint` passes on a migration scaffolded from each estate

## Notes
- SPEC 5.3 limits `legacy.tool` to SQL Server and report tools, and SPEC 6.6 names `tsql`. One `/change-request` ("legacy sources beyond SQL Server") should open the enum, 6.x and SPEC 10 for all the new source problems at once.
- Facts to verify first (docs-researcher): the catalog views and permissions per engine, `pg_stat_statements` availability, sqlglot coverage of PL/pgSQL.

## Log
<!-- newest first: date, what changed, what is left -->
