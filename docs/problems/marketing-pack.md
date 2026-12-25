# `marketing-pack`: Marketing migrations start from a blank page

- **Status:** solved
- **Depends on:** [`industry-packs`](industry-packs.md)
- **SPEC:** 15.4, 15.5, 11, 25; D-038

## Problem
The `marketing` pack is empty, so spend, attribution and return reports re-derive lookback windows and exchange rates each time. The two marketing demo migrations have a manifest and nothing else.

## Why it matters
Spend is in USD and revenue in VND: a ROAS that mixes them, or takes the rate of another day, looks plausible and is wrong.

## Scope
- `marketing` complete and `stable` with the metrics and reference entities of SPEC 15.4, `attributed_revenue` (last touch with lookback) included
- Metrics that convert money through the `fx_rates` reference entity with a declared rate rule (D-038), on top of the metric currency field that `industry-packs` adds (Q-051)
- MKT-001 and MKT-002 with reference solutions, wrong-transform goldens, reconciliation and control figures, like the retail migrations
- `ref.marketing.fx_rate_monthly` read by a root transform

## Solved when
- `uv run harness verify MKT-001` and `MKT-002` pass V1 to V9 and V13 on the reference engine with both transform bindings, with V8 active
- Every metric of `marketing` passes its fixtures through both semantic bindings
- A metric that adds money in different currencies without a conversion fails lint
- Every quirk of MKT-001 and MKT-002 has a wrong transform that fails at its intended step with its intended hint
- MKT-001 and MKT-002 are `implemented`, with valid G1 and G2 records

## Notes
- Split from `industry-packs` on 2026-12-24 (owner), which proves the pattern on retail first.
- Sources follow D-053: content is written by the project; the Databricks industry data models only check that nothing major is missing and are never opened or copied; CDM is a reference only, nothing copied.
- Draft with the `pack-sme` subagent; the owner reviews every metric definition before this is marked solved.
- The state `verified` waits for V10 to V12 (`agent-runtime`) and V14 (`report-layer`).
- MKT-001 needs LibreOffice for its `.xls` workbook (D-040), so its tests run in the CI part that installs it.

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-25: the owner approved the pack, three late additions included, and signed G1 and G2 and marked the problem solved. MKT-001 and MKT-002 are `implemented`, V1 to V9 and V13 green at the root. Left for later problems: `verified` (V10 to V12, V14), the SPEC wording proposed in Q-121 to Q-126.
- 2026-12-25: built `marketing` 1.0.0 (14 metrics, 5 reference entities, glossary, checks, parity profiles), currency conversion in metrics for both semantic bindings, `timestamp_add`, `legacy.oracle.deduplicate`, measures that a formula of the workbook adds, V4 for file and API sources, hints for a wrong rate and a changed lookback; MKT-001 and MKT-002 from source to mart with reference solutions, seven wrong transforms (six for the quirks, one for a missing rate), L2 recons and one control figure each. spec-guardian blocked once, then passed with follow-ups; all fixed with tests or recorded. The full suite then found two more gaps, both fixed: a misspelled measure with an expression passed, and a wrong transform could not expect a rule of V8.
- 2026-12-25: plan approved. Owner decisions: the duplicate orders that the macro of MKT-002 removes are declared in `legacy.oracle`; a period with an amount that has no rate has no converted total; the transform finds the last touch and the metric filters it by a number of days; the goal is `implemented`, with G1 and G2 of both migrations signed in one go at the end. Status in-progress.
