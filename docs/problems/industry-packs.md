# `industry-packs`: Retail migrations start from a blank page, and no pack shows how it is done

- **Status:** solved
- **Depends on:** [`semantic-layer`](semantic-layer.md), [`modeling-patterns`](modeling-patterns.md), [`reference-data`](reference-data.md)
- **SPEC:** 15.4, 15.5, 11, 25

## Problem
Without curated metrics, fixtures with edge cases and source-system notes, each migration re-derives the same definitions and repeats the same mistakes.

## Why it matters
Packs turn domain experience into tests.

## Scope
- `retail-ecommerce` complete and `stable`; the shared frame for every pack: the currency of a metric (Q-051, D-038), wrong transforms with V8 active
- RET-001 bound to the pack metrics; RET-002 and RET-003 with reference solutions and wrong-transform goldens (moved from `parity` on 2026-12-23), run by the runner that `parity` builds
- Reconciliation of the three migrations at the root: generated L0 to L2 where possible, control figures signed with G2 (from `reconciliation`)
- `telco` and `marketing` have their own problems, [`telco-pack`](telco-pack.md) and [`marketing-pack`](marketing-pack.md) (owner, 2026-12-24)

## Solved when
- `uv run harness verify RET-001`, `RET-002` and `RET-003` pass V1 to V9 and V13 on the reference engine with both transform bindings, with V8 active
- Every metric of `retail-ecommerce` and `core` passes its fixtures through both semantic bindings (`uv run harness metrics test --all`)
- Every quirk of RET-001 to RET-003 has a wrong transform that fails at its intended step with its intended hint
- RET-001 to RET-003 are `implemented`, with valid G1 and G2 records

## Notes
- Draft with the `pack-sme` subagent; you review every metric definition before this is marked solved.
- 2026-12-24 (owner): the first version asked that all 8 migrations reach `verified`. That state waits for V10 to V12 (`agent-runtime`, which depends on this problem) and V14 (`report-layer`), so the problem that closes the last of these steps moves the migrations on, and TEL and MKT come with their packs.
- 2026-12-23 (from `semantic-layer`): once the root RET-001 mart names a `harness.metricRef`, V8 runs before V9 on every verify, so the wrong-transform goldens (for example `no_vat.yaml`) may fail at V8 first; their `expect` must allow it. V8 findings carry no Appendix D category yet (Q-085, Q-088).
- 2026-12-22: sources follow D-053 (Databricks industry data models only to check coverage, never opened or copied; CDM as a reference only). The demo packs declare `id_prefix` RET, TEL and MKT (SPEC 15.1). The other industries and the functional areas have their own problems, which depend on this one (SPEC 15.4.1).

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-24: the owner approved the retail pack, added two waivers, signed G1 and G2 of the three migrations and marked the problem solved. RET-001 to RET-003 are `implemented`. Left for later problems: `verified` (V10 to V12, V14), TEL and MKT, the conversion of amounts, the SPEC wording proposed in Q-111, Q-112, Q-114 and Q-118.
- 2026-12-24: built `retail-ecommerce` 1.0.0 (18 metrics, 8 reference entities, glossary, 6 checks, 2 parity profiles), the currency of a metric, coarser parts of a ratio, `expect.first`; RET-001 bound to the metrics with a generated L2; RET-002 and RET-003 from source to mart with reference solutions, five wrong transforms, L2 recons for every hop and one control figure each. spec-guardian blocked once (no control figure for RET-002 and RET-003; rows lost outside the parity cases stayed green; two currencies in a plain ratio passed lint), then passed with follow-ups; all fixed with tests or recorded (Q-111 to Q-118).
- 2026-12-24: plan approved. Owner decisions: split off `telco-pack` and `marketing-pack`; the goal here is `implemented`, not `verified`; the owner signs G1 and G2 of the three retail migrations in one go at the end; `evals/reference/RET-001` may get declarations only (metric, entity, column map, legacy contract), its SQL, columns and parity numbers stay. Status in-progress.
