# `evidence-successor`: The Evidence binding is pinned to a version that nobody develops any more

- **Status:** open
- **Depends on:** [`report-layer`](report-layer.md)
- **SPEC:** 40.2 (D-035, D-036, Q-028)

## Problem
The `evidence` report binding is pinned to Evidence 40.1.8, the last release on npm. Since August 2026 new work goes into another product, Evidence Core.

## Why it matters
The pinned packages get no fixes, and Node 22 reaches its end of life on 2027-04-30. The two-binding rule of the report layer rests on this binding.

## Scope
- A comparison of Evidence Core with at least one other BI-as-code tool: licence, project layout, DuckDB source, inputs, build without a server, and how the built numbers can be read back
- A decision of the owner on the tool (D-035 may need a new decision)
- The new binding, and the removal of the pinned npm project

## Solved when
- `uv run harness report test --all --sandbox --build` passes with the new binding on a supported version of Node, or without Node
- The two-binding rule of the report layer holds without Evidence 40.1.8
- V14 stays green for every demo migration

## Notes
- After the main path (owner, 2026-12-28). The owner chose to pin the old version until then.

## Log
<!-- newest first: date, what changed, what is left -->
