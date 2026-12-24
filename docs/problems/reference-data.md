# `reference-data`: Mappings, FX rates and exclusion lists live in spreadsheets nobody reviews

- **Status:** solved
- **Depends on:** [`transforms`](transforms.md), [`signoff`](signoff.md)
- **SPEC:** 33, RDM-001

## Problem
Channel maps, test SIM lists, FX rates and category lists change numbers in every report that uses them, yet they are edited in workbooks with no checks, no history and no view of what a change will move.

## Why it matters
A one-line mapping change can shift a KPI more than any code change. It needs the same review and evidence as code.

## Scope
- Refdata specs `reference_data/<domain>/<name>.refdata.yaml` plus data files, with `ref.*` contracts in `catalog/contracts/reference/`
- Rendering: `plain_sql` create and insert, `dbt` seeds; conformance across both bindings
- RDM-001: unique key, non-overlapping effective ranges, steward approval on change
- Impact analysis through lineage with before and after totals
- Demo data: TEL-003 channel map, TEL-001 test SIM list, MKT-001 FX rates, RET-002 gift category list
- Standards plugins for RDM-001 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- Reference data loads identically with `plain_sql` and `dbt`
- A channel-mapping change produces an impact report and is refused without steward approval
- RDM-001 catches overlapping effective ranges
- SPEC 24 criterion 20 passes

## Notes
- Split from `transforms` on 2026-12-21 (owner approved).

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-23: the owner accepted the four demo tables, signed their approval records and marked the problem solved. The guard passes against `main`.
- 2026-12-23: spec-guardian review, blocked with 5 major and 4 minor findings, all fixed with a test each. A build refuses two tables of one name with every binding; lint wants one table per contract, no transform that writes one, and the folder of the id's domain; the domain of the id decides who approves; `approve` computes the impact again in `solo`, and the guard compares the marts and the control figure flag of a record with the project; the database computes the differences per group; links and broken specs are RDM-001 findings. The user docs are a section of `transforms.md`, because SPEC fixes the list of pages.
- 2026-12-23: built. `harness transform build` and `harness verify` load reference tables with both bindings; RDM-001 checks the rows; `harness refdata impact|request|approve|status`; the guard asks for the steward's approval of exactly the change; four draft demo tables; user docs; Q-100 to Q-103. Left: the owner's review of the four tables and their approval records.
- 2026-12-23: plan approved. Owner decisions: a steward approves a change with a signed record `reference_data/<domain>/<name>.approval.yaml` (the label `oracle-change-approved` cannot replace it), and a new table needs one too; the four demo tables live at the root, so the owner signs them before the merge; the impact report shows totals, changed rows and the difference per grouping column of each mart. Status in-progress.
