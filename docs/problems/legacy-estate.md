# `legacy-estate`: There is no realistic legacy estate to practice on

- **Status:** solved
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
- `demo/docker-compose.yml` with the `legacy` profile (SQL Server 2019 Developer, on by default); `demo/images.lock`. The opt-in profiles of SPEC 22.1 belong to the problems that use them: `catalog` to `catalog-and-lineage`, `bi` to `report-layer`, `alerts` to `monitoring-and-alerting` (owner approved, 2026-12-18)
- `harness demo setup|reset|mutate [--drift|--gap]`, `--no-docker`

## Solved when
- `uv run harness demo setup` takes under 30 seconds without Docker images to pull
- Every quirk in SPEC 15.5 exists in the generated SQL or workbook at the stated location

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-18: marked solved by the owner, who was asked to open the 8 workbooks in Excel first. A workbook that Excel wants to repair is a bug of this problem.
- 2026-12-18: built the estate in `demo/` and `harness demo setup|reset|mutate`. `setup` takes 12 to 15 seconds with SQL Server (image present) and about 2 without Docker.
  - Data: three databases for 2026-01 to 2026-06, seeded; February revenue equals the figures in `control-figure.yaml`. 14 T-SQL objects, 4 of them without any run in the usage window.
  - Answers: `demo/estate/expected*.py` computes every case in Python without SQL, and the T-SQL on a real SQL Server 2019 returns the same for all 16 cases. Every quirk can be switched off, and then the numbers change.
  - Workbooks: pivots, formulas with saved results, Power Query, VBA and `.xls`. LibreOffice opens all 8 with the right formulas, pivots and macros.
  - Deviation from the plan: no `xlwt`. Parts of it have a 4-clause BSD and an LGPL licence, its repository is archived, and it cannot save formula results. `demo/estate/workbooks/biff.py` writes the file instead.
  - Review by spec-guardian: no blocker. Fixed: recovery of `setup` and `reset` after a bad port or without Docker, `mutate` changes both engines or neither, port checks before anything is removed, and Excel tests that compare the logic and not only its words.
  Left: open the 8 workbooks once in real Excel (owner).
