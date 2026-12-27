# `report-layer`: Rebuilt reports would be hand-made in a BI tool and impossible to verify

- **Status:** in-progress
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
- 2026-12-27: plan approved. Owner decisions: the Lightdash server becomes the problem `lightdash-live`, here the YAML is checked against the official schemas; Node LTS is installed for the user only and CI must build the Evidence project; a difference from an old workbook fails V14 for all 8 migrations (`gating`); each report gives two workbooks, `.vi.xlsx` and `.en.xlsx`. Status in-progress.
