# `telco-pack`: Telco migrations start from a blank page

- **Status:** solved
- **Depends on:** [`industry-packs`](industry-packs.md)
- **SPEC:** 15.4, 15.5, 11, 25

## Problem
The `telco` pack is empty, so churn, ARPU and recharge reports re-derive definitions that differ between every two operators. The three telco demo migrations have a manifest and nothing else.

## Why it matters
Churn and ARPU are the numbers that telco reports argue about most: who counts as active, on which day, over which denominator.

## Scope
- `telco` complete and `stable` with the metrics and reference entities of SPEC 15.4
- TEL-001, TEL-002 and TEL-003 with reference solutions, wrong-transform goldens, reconciliation and control figures, like the retail migrations
- The root transform that replaces the ETL procedure `usp_LoadSubscriberDaily`, shared and named by `target_ref` (Q-080, SPEC 24 criterion 26): one row per subscriber and day, as in the legacy table (Q-119)
- `ref.telco.test_sim_prefix` and `ref.telco.recharge_channel_map` read by root transforms

## Solved when
- `uv run harness verify TEL-001`, `TEL-002` and `TEL-003` pass V1 to V9 and V13 on the reference engine with both transform bindings, with V8 active
- Every metric of `telco` passes its fixtures through both semantic bindings
- Every quirk of TEL-001 to TEL-003 has a wrong transform that fails at its intended step with its intended hint
- TEL-001 to TEL-003 are `implemented`, with valid G1 and G2 records

## Notes
- Split from `industry-packs` on 2026-12-24 (owner), which proves the pattern on retail first.
- Sources follow D-053: content is written by the project; the Databricks industry data models only check that nothing major is missing and are never opened or copied; CDM is a reference only, nothing copied.
- Draft with the `pack-sme` subagent; the owner reviews every metric definition before this is marked solved.
- The state `verified` waits for V10 to V12 (`agent-runtime`) and V14 (`report-layer`).

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-25: the owner approved the pack and signed G1 and G2 of the three migrations and marked the problem solved. TEL-001 to TEL-003 are `implemented`, V1 to V9 and V13 green at the root. Left for later problems: `verified` (V10 to V12, V14), MKT, a source with the history of the subscription type (Q-119), the SPEC wording proposed in Q-119 and Q-120.
- 2026-12-25: built `telco` 1.0.0 (18 metrics, 5 reference entities, glossary, checks, parity profiles), the canonical functions `hour_start` and `substring`, V4 for tables that a transform or reference data replaces, the hint `time` for a moved period; TEL-001 to TEL-003 from source to mart with reference solutions, eight wrong transforms, L2 recons for every hop and one control figure each. The daily status replaces `usp_LoadSubscriberDaily` and equals the legacy table row by row. spec-guardian passed with follow-ups (V4 missed a second writer of a table; a recharge with a date far ahead opened empty months; past months move when a subscriber changes type); all fixed with tests or recorded. The last CI part ran into its 20 minute limit, so it is split in five.
- 2026-12-25: plan approved. Owner decisions: the shared transform keeps the subscriber status per day, built from the activation, port-out and recharge dates, and `dimension_scd2` stays proven in the test project (Q-119); the goal is `implemented`, with G1 and G2 of the three migrations signed in one go at the end. Status in-progress.
