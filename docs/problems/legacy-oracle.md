# `legacy-oracle`: There is no reproducible answer to "what does the legacy return?"

- **Status:** in-progress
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
- 2026-12-22: plan approved. Owner decisions: emulated oracle equals `.oracle.csv` for all 16 cases, postfilters tested where Excel only filters rows (RET-002, RET-003, TEL-001) and `legacy_expr` on RET-001; a CI job `legacy-live` runs SQL Server from the pinned image; `emulation.sql` is one T-SQL SELECT in `tests/golden/emulation/<ID>/`, reviewed by the owner; RET-003 stays `snapshot` but gets an emulation to prove live equals emulated; the oracle layer is dialect-neutral with T-SQL corrections only. Status in-progress.
