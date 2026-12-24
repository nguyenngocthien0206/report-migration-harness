# `telco-pack`: Telco migrations start from a blank page

- **Status:** open
- **Depends on:** [`industry-packs`](industry-packs.md)
- **SPEC:** 15.4, 15.5, 11, 25

## Problem
The `telco` pack is empty, so churn, ARPU and recharge reports re-derive definitions that differ between every two operators. The three telco demo migrations have a manifest and nothing else.

## Why it matters
Churn and ARPU are the numbers that telco reports argue about most: who counts as active, on which day, over which denominator.

## Scope
- `telco` complete and `stable` with the metrics and reference entities of SPEC 15.4
- TEL-001, TEL-002 and TEL-003 with reference solutions, wrong-transform goldens, reconciliation and control figures, like the retail migrations
- The root transform that replaces the ETL procedure `usp_LoadSubscriberDaily`, shared and named by `target_ref` (Q-080, SPEC 24 criterion 26)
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
