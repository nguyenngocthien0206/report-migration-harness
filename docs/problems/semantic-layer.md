# `semantic-layer`: Metrics are defined differently in every tool

- **Status:** open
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
