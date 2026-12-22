# `oracle-db-source`: Logic hidden in Oracle Database views and PL/SQL packages is invisible

- **Status:** open
- **Depends on:** [`legacy-oracle`](legacy-oracle.md), [`legacy-sql-extraction`](legacy-sql-extraction.md)
- **SPEC:** 5.3, 5.4, 6.1, 6.2, 6.6, 10 (needs a `/change-request`)

## Problem
Oracle Database estates keep report logic in views, PL/SQL packages, procedures and scheduler jobs that load staging tables. The harness cannot read any of them.

## Why it matters
Oracle is one of the most common legacy warehouses; without it the harness skips a large share of real migrations.

## Scope
- Extractor `oracle_object`: `ALL_VIEWS`, `ALL_SOURCE`, `ALL_ARGUMENTS`, `ALL_DEPENDENCIES`; packages split into their procedures and functions; ref-cursor result sets; procedural features (cursors, loops, dynamic SQL, `EXECUTE IMMEDIATE`, autonomous transactions)
- ETL chain from `DBMS_SCHEDULER` jobs and procedures that write tables
- Usage from `V$SQL` / `V$SQLAREA` without extra licences; AWR only when the owner says the Diagnostics Pack is licensed
- Oracle: `live` read-only; `emulated` with Oracle corrections (`NVL`, `DECODE`, `TRUNC` on dates, empty string as null, `ROWNUM`) and reviewed `emulation.sql` for procedural objects
- Synthetic estate on Oracle Database Free in Docker (pinned), at least two export objects

## Solved when
- Golden inventory and bundles for the synthetic estate
- `live` and `emulated` outputs are identical for every case
- A package procedure with a ref cursor is extracted with its result set

## Notes
- Verify first: the licence of the Oracle Free image for CI use, which `V$` views need which grants, and the AWR licensing rule.
- Shares the `/change-request` of `postgres-mysql-sources`.

## Log
<!-- newest first: date, what changed, what is left -->
