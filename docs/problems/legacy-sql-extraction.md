# `legacy-sql-extraction`: Business logic hidden in SQL Server views, procedures and ETL chains is invisible

- **Status:** solved
- **Depends on:** [`legacy-estate`](legacy-estate.md), [`artifact-validation`](artifact-validation.md)
- **SPEC:** 6.1 to 6.3, 5.4

## Problem
Export objects carry filters, rounding, status mappings and upstream ETL procedures that nobody documented. Reading them by hand does not scale and misses procedural tricks (temp tables, dynamic SQL).

## Why it matters
You cannot migrate logic you have not found.

## Scope
- `sqlserver_object` extractor: parameters, result sets, procedural features, reads and writes, dependencies, upstream ETL chain, role classification
- `harness inventory scan --source sqlserver`, `harness inventory plan --create`, `harness extract <ID>`
- `inventory/plan.yaml` with its schema. People complete title, pack, owner, reviewers, priority and regulatory there before `--create` (SPEC 6.1, D-050)
- Live catalog scan permissions handled as in SPEC 6.1 (warnings, never failures)
- Stub extractors: ssrs, crystal, oracle_reports, bo, cognos, microstrategy, access; `manual` extractor

## Solved when
- The inventory classifies export, ETL and helper objects and flags at least 2 retire candidates
- `uv run harness extract <ID>` matches golden object bundles for all 8
- The TEL-002 upstream ETL procedure is detected and attached as `legacy.upstream`
- Every migration that `harness inventory plan --create` scaffolds passes `harness lint`

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-20: marked solved by the owner.
- 2026-12-20: built. T-SQL reader in `core/sql/tsql`, inventory and plan in `core/inventory`, `harness inventory scan|plan`, `harness extract`, the `sqlserver_object` and `manual` extractors, 7 stubs with an approach, a read-only `sqlalchemy` connector and the `env` secrets binding.
  - Inventory of the demo estate: 8 exports to migrate, 4 to retire, 1 ETL procedure and 1 helper to absorb.
  - Live scan checked on SQL Server 2019 in Docker: a login with only the documented grants gives the same inventory and the same bundles as the scripts, and inferred column types equal those the server describes. A login with fewer rights gets a part and warnings.
  - By hand: the `sqlalchemy` connector with `mssql+pyodbc` and ODBC driver 18.5 ran `inventory scan` and `extract` in a temporary container. A wrong password and a missing driver give exit code 3 without the password.
  - Reviewed three times by the spec-guardian, and blocked twice. First: a broken manifest was replaced, answers of people got lost, a part of a password was shown, and some lineage was wrong but marked `complete`. Then: joins in parentheses lost tables, and an extract could delete a file of a person. The third review passed with six follow-ups (two major), which are fixed too. Every finding has a regression test. A query now also fails the check when the reader did not come across one of its tables, so a new gap of this kind gives `partial`.
  - Left for other problems: workbooks (`excel-logic-extraction`), the live tests in CI (`legacy-oracle`), writing connectors (`ingestion`).
