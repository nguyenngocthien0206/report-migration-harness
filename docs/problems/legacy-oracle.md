# `legacy-oracle`: There is no reproducible answer to "what does the legacy return?"

- **Status:** solved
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
- 2026-12-22: marked solved by the owner, who accepted the three `emulation.sql` files; the `legacy-live` CI job runs on the first push.
- 2026-12-22: live run on this machine (x86-64, Docker, SQL Server 2019 from the pinned image, `HARNESS_REQUIRE_SQLSERVER=1`): `tests/oracle/test_live.py`, `tests/estate/test_sqlserver.py` and `tests/extraction/test_live_scan.py` gave 53 passed, 0 skipped. `live` equals `emulated` and the golden for all 16 cases (bullet 2), so the inferred T-SQL behaviour of Q-076 is measured. Full suite after the review fixes: 7289 passed, 54 skipped. Left: the owner's review of the three `emulation.sql` files; the `legacy-live` CI job runs on the first push.
- 2026-12-22: built `harness.core.legacy_oracle` (modes `live`, `emulated`, `snapshot`, `workbook_snapshot`; `legacy_filter`, `postfilter` and `legacy_expr` as canonical SQL on the reference engine), the T-SQL corrections in `harness.core.sql.tsql.emulation`, `harness oracle run`, connector `call()` for procedures, LGC-001 and LGC-002 with goldens, the CI job `legacy-live`, and the `emulation.sql` files of RET-002, RET-003 and TEL-002 in `tests/golden/emulation/`. Root `inventory/plan.yaml` regenerated after the workbook scan. Q-075 to Q-081 recorded. Results: emulated equals the goldens for all 16 cases, postfilters and `legacy_expr` equal the reports (bullet 1); criterion 26 passes, with the transform itself left to `modeling-patterns` (Q-080); coverage of the new core modules 87%; full suite green. spec-guardian blocked on bullet 2: `live` = `emulated` has not run anywhere, because the SQL Server image is not pulled here and CI runs only after a push. The majors (no test of `call()`, `max_rows` before the filters, criterion 26 reading, records) and the minors were fixed with tests or recorded. Left: one green run of `tests/oracle/test_live.py` (locally after `docker pull`, or the `legacy-live` job), the owner's review of the three `emulation.sql` files.
- 2026-12-22: plan approved. Owner decisions: emulated oracle equals `.oracle.csv` for all 16 cases, postfilters tested where Excel only filters rows (RET-002, RET-003, TEL-001) and `legacy_expr` on RET-001; a CI job `legacy-live` runs SQL Server from the pinned image; `emulation.sql` is one T-SQL SELECT in `tests/golden/emulation/<ID>/`, reviewed by the owner; RET-003 stays `snapshot` but gets an emulation to prove live equals emulated; the oracle layer is dialect-neutral with T-SQL corrections only. Status in-progress.
