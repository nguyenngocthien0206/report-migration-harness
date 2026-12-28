# `report-layer`: Rebuilt reports would be hand-made in a BI tool and impossible to verify

- **Status:** solved
- **Depends on:** [`semantic-layer`](semantic-layer.md), [`excel-logic-extraction`](excel-logic-extraction.md), [`telco-pack`](telco-pack.md), [`marketing-pack`](marketing-pack.md)
- **SPEC:** 40, 39

## Problem
Users need reports, not marts. Building them by hand in a BI tool loses neutrality and parity.

## Why it matters
The report is what users judge the migration by.

## Scope
- Report spec schema and loader; RPT rules
- Report bindings: `excel` (full), `evidence` (render, build when Node is present), `lightdash` (render, checked against the official JSON Schemas; the upload is [`lightdash-live`](lightdash-live.md)), stubs `superset`, `metabase`
- Report conformance suite; V14 report parity (L3b) against replaced workbooks
- Report specs for all 8 demo migrations
- Standards plugins for RPT-002 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- SPEC 24 criterion 27 passes
- `uv run harness verify RET-001` includes a green V14
- The Excel report for RET-001 opens without errors, and its values equal the harness-computed datasets

## Notes
- 2026-12-24 (from `industry-packs`): the report specs of all 8 migrations and V14 need the marts of the telco and marketing migrations, so this depends on their packs. Of this problem and `agent-runtime`, the one that is solved last removes the pending entry of `verified` in `lifecycle.py` and moves the migrations there with G3 (SPEC 24 criterion 2).
- 2026-12-27 (owner): the opt-in `bi` profile and the upload moved to `lightdash-live`.
- Verification checkpoints Q-028 and Q-029 are answered here.

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-28: the owner opened the eight Excel reports, approved the wording and the drop of `StoreStatus` (RET-003), and marked the problem solved. Built: the report spec with ratios, labels and `report_parity`; numbers computed in `harness.core.report` with Decimal; bindings `excel`, `evidence` (40.1.8 with a lock file, built by Node in CI) and `lightdash` (YAML checked with the official schemas); `harness report render` and `harness report test`; V14, active for all eight migrations with 1,202 numbers equal to the old workbooks; RPT-002, and PRS-001 for result columns (Q-071); eight reports. spec-guardian passed twice with follow-ups, all fixed with tests. Left for others: the Lightdash server (`lightdash-live`), another tool than Evidence 40.1.8 (`evidence-successor`), sending reports (`deliveries`), `verified` and G3 (`agent-runtime`), the SPEC wording proposed in Q-127 to Q-135.
- 2026-12-27: plan approved. Owner decisions: the Lightdash server becomes the problem `lightdash-live`, here the YAML is checked against the official schemas; Node LTS is installed for the user only and CI must build the Evidence project; a difference from an old workbook fails V14 for all 8 migrations (`gating`); each report gives two workbooks, `.vi.xlsx` and `.en.xlsx`. Status in-progress.
