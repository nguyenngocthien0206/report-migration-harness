# `modeling-patterns`: Dimensions, history and snapshots are rebuilt by hand in every mart

- **Status:** solved
- **Depends on:** [`transforms`](transforms.md)
- **SPEC:** 32, TRF-006, TRF-007

## Problem
Without shared patterns, every migration writes its own slowly changing dimension, snapshot and bridge logic, and each one handles history, late data and unknown members differently.

## Why it matters
Telco subscriber status, inventory snapshots and month calendars appear in most demo reports. Getting history wrong silently changes every number built on it.

## Scope
- Patterns of SPEC 32 not built in `transforms`: `dimension_scd0`, `dimension_scd1`, `dimension_scd2` (MERGE in `plain_sql`, snapshots in `dbt`), `snapshot`, `fact_accumulating_snapshot`, `bridge`, `calendar` (core pack), with `surrogate_key()`
- Conformed dimension registry `catalog/conformed_dimensions.yaml` and TRF-006
- Late-arriving data: `unknown_member` and the TRF-007 checks
- Goldens: TEL-002 SCD2 subscriber status history, RET-003 periodic inventory snapshot
- Standards plugins for TRF-006, TRF-007 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- Every SPEC 32 pattern passes transform conformance with both bindings
- TEL-002 SCD2 history and RET-003 periodic snapshot match their golden outputs
- SPEC 24 criterion 19 passes

## Notes
- Split from `transforms` on 2026-12-21 (owner approved): `transforms` builds the engine, both bindings and the patterns RET-001 needs (`select`, `fact_transaction`, `fact_periodic_snapshot`).

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-23: the owner reviewed the `calendar` and `holidays` contracts of `core` 1.2.0, accepted them as drafted, and marked the problem solved. Draft markers removed, `packs.lock` and the root RET-001 evidence regenerated.
- 2026-12-23: built every SPEC 32 pattern in `plain_sql` and `dbt` (`harness.core.transform.patterns`, `state`, `calendar`), `--run-at`, `:unknown_member`, TRF-006 and TRF-007 with goldens, core pack 1.2.0 with draft `calendar` and `holidays` contracts, the TEL-002 and RET-003 goldens, Q-091 to Q-099, docs EN/VI. The tests found two bugs, both fixed: composite keys that dbt joins to the same id, and a null in a required column that spoiled a history for good. spec-guardian blocked once: a change of the preferred binding or a run that stopped halfway lost versions, and keys were checked before the cast; fixed (the contract's table is the only record of a history) with tests that fail on the old code. Left: the owner's review of the two core contracts.
- 2026-12-23: plan approved. Owner decisions: history patterns (scd2, snapshot) take their validity times from a harness `run_at` (`--run-at`, default now in UTC; dbt through an overridden `snapshot_get_time`); the TEL-002 and RET-003 goldens live in test projects under `tests/fixtures/modeling` with goldens computed in Python in `tests/golden/modeling`, while the root reference solutions stay with `industry-packs`; `pack-sme` drafts the core calendar contract (core 1.2.0) for the owner's review; one branch. Status in-progress.
