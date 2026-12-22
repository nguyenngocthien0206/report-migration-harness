# `legacy-oracle`: There is no reproducible answer to "what does the legacy return?"

- **Status:** open
- **Depends on:** [`legacy-sql-extraction`](legacy-sql-extraction.md), [`excel-logic-extraction`](excel-logic-extraction.md)
- **SPEC:** 6.6, 5.3

## Problem
Parity needs the legacy result for given parameters, every time, on demand, including logic applied in Excel.

## Why it matters
Without it, "matches the old report" is an opinion.

## Scope
- Oracle execution `live` (SQL Server in Docker), `emulated` (DuckDB, with `emulation.sql` for procedural objects), `snapshot`, `workbook_snapshot`
- Postfilter and `legacy_expr` support
- Standards plugins for LGC-001, LGC-002 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- Emulated oracle outputs plus postfilters equal golden outputs for every case
- `live` and `emulated` outputs are identical for all 8 cases; `harness demo setup --no-docker` still works
- SPEC 24 criterion 26 passes

## Log
<!-- newest first: date, what changed, what is left -->
