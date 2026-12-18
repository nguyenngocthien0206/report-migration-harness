# `legacy-estate`: There is no realistic legacy estate to practice on

- **Status:** open
- **Depends on:** [`skeleton`](skeleton.md)
- **SPEC:** 15.5, 15.6, 22.1

## Problem
Real company files cannot be used (D-041). Without a synthetic estate that hides logic the way real ones do, every later check would be tested against toy data.

## Why it matters
The demo is the test bed for every other problem.

## Scope
- `demo/generate.py`: three SQL Server-shaped systems; scripted T-SQL for views, export procedures and ETL procedures; usage CSV and job list
- The 8 workbooks (pivots, formula patterns, a Power Query query, manual reference sheets, pasted export snapshots; MKT-001 as `.xls`), the RET-003 snapshot, golden outputs
- RET-003 and MKT-002 are `.xlsm` files that contain VBA, with their modules also exported as text (SPEC 5.4.1, D-049). To verify first: how to generate a workbook with a synthetic VBA project without Excel
- File-drop and mock-API sources for MKT
- `demo/docker-compose.yml` with the `legacy` profile (SQL Server 2019 Developer, on by default) and opt-in `catalog`, `bi`, `alerts`; `demo/images.lock`
- `harness demo setup|reset|mutate [--drift|--gap]`, `--no-docker`

## Solved when
- `uv run harness demo setup` takes under 30 seconds without Docker images to pull
- Every quirk in SPEC 15.5 exists in the generated SQL or workbook at the stated location

## Log
<!-- newest first: date, what changed, what is left -->
