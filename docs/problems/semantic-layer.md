# `semantic-layer`: Metrics are defined differently in every tool

- **Status:** solved
- **Depends on:** [`pack-framework`](pack-framework.md), [`transforms`](transforms.md)
- **SPEC:** 15.2, 10

## Problem
Net revenue in a dashboard, a notebook and a mart should be one definition, rendered to whatever semantic tool is used.

## Why it matters
Metric drift is the second most common reason reports disagree.

## Scope
- Semantic bindings `sql_views` and `metricflow`, `ossie` export (render only)
- Semantic conformance suite; V8

## Solved when
- `uv run harness metrics test --all` is green through both bindings for `packs/core` and every pack metric that exists
- A changed mart formula fails V8 before V9; the Ossie export lists unsupported constructs
- SPEC 24 criterion 7 passes

## Notes
- Verification checkpoints Q-004, Q-005 and Q-015 are answered here.

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-23: the owner reviewed the six `core` metrics, the `transactions` reference contract and the 19 fixtures, kept all six, and marked the problem solved. Draft markers removed, `packs.lock` regenerated.
- 2026-12-23: built. `harness.core.semantic` resolves metrics with their parts, entity and fixtures, compiles canonical SQL for the four metric types, loads fixtures into the reference engine and runs them through every full binding; `harness metrics test|render`; bindings `sql_views` (views), `metricflow` (native: one semantic model per reference entity, MetricFlow filters and aggregates, SQL from `explain` runs in the sandbox) and `ossie` (render only, 0.1.1, validated against the vendored schema, `unsupported.yaml`); V8 in `harness verify`; `packs/core` 1.1.0 with the `transactions` reference entity, six metrics and 19 fixtures; reference contracts checked as ODCS 3.2.0; semantic bindings in the platform profiles (Q-005). Deviations from the plan: V8 needs no build and runs after V1 to V3 even when V4 or V5 failed; `metrics test` exits 2 (not 3) for a binding that is not installed, as every `BindingNotInstalledError`, and V8 gives a warning for it; six core metrics instead of four (owner to decide); MetricFlow runs as `dbt parse` plus `explain`, without dbt-metricflow (Q-089); Ossie folds filters and rounding into the expression (Q-090); V8 compares at fixture-total level (Q-088); root RET-001 V8 is `skipped`. spec-guardian: pass with follow-ups; fixed: `--out` is cleared only when it holds a valid render, no sqlglot in the bindings, native MetricFlow (owner), V8 after V4/V5 failures, metric paths as locations, rounding allowance on both sides, only `in.*` inputs of the mart with a matching major and one per entity, a missing tool as a warning and a broken tool as exit 3, a protocol test. Re-review: pass with follow-ups; fixed: a project dbt or MetricFlow refuses is exit 1 (not 3), V8 fails when no semantic binding ran, the job carries the profile's SQL dialect, a test of the native MetricFlow structure; the shared time spine and the untested time-column filter are recorded in Q-089. Left: no test runs V8 and V9 together with V8 active (the example project has no V9 oracle and root V8 is `skipped`); the order is checked in the pipeline, the example template `binding_templates/metricflow/orders.yml` is a copy of `docs/examples` and is not read, the owner reviews the core metrics, follow-ups for `industry-packs` are in its notes.
- 2026-12-23: plan approved. Owner decisions: `pack-sme` drafts a generic reference entity and four core metrics (simple, ratio, derived, cumulative) with three fixtures each, `core` goes to 1.1.0 and the owner reviews them; V8 is built and tested on the example project, while root RET-001 reports V8 `skipped` until `industry-packs` adds retail metrics and the root `harness.metricRef` (its mart contract must equal the oracle in `evals/reference`). Status in-progress.
