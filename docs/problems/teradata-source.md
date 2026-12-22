# `teradata-source`: Logic hidden in Teradata views, macros and BTEQ scripts is invisible

- **Status:** open
- **Depends on:** [`legacy-oracle`](legacy-oracle.md), [`legacy-sql-extraction`](legacy-sql-extraction.md)
- **SPEC:** 5.3, 5.4, 6.1, 6.2, 6.6, 10 (needs a `/change-request`)

## Problem
Teradata warehouses keep report logic in views, macros, stored procedures and BTEQ scripts run by a scheduler. The harness reads none of them.

## Why it matters
Teradata to lakehouse is one of the most common warehouse migrations.

## Scope
- Extractor `teradata_object`: `DBC.TablesV`, `DBC.ColumnsV`, `SHOW VIEW` / `SHOW MACRO` / `SHOW PROCEDURE` text, parameters, result sets, procedural features
- BTEQ scripts as files: statements, exports and the tables they write (the upstream chain)
- Usage from DBQL tables where logging is on
- Oracle: `live` read-only, `emulated` with Teradata corrections (`QUALIFY`, `FORMAT`, date arithmetic, case-insensitive comparison by default)

## Solved when
- Golden bundles for a synthetic estate of views, macros and BTEQ scripts
- `emulated` outputs equal golden outputs for every case
- `live` equals `emulated` where a Teradata instance is available, otherwise the gap is recorded

## Notes
- Verify first: whether any Teradata image can run in CI (Teradata Vantage Express is a VM, not a container); without it, `live` tests stay local.

## Log
<!-- newest first: date, what changed, what is left -->
