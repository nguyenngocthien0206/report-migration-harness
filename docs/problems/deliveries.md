# `deliveries`: People who received the old Excel files would silently stop getting them

- **Status:** open
- **Depends on:** [`report-layer`](report-layer.md)
- **SPEC:** 34

## Problem
The old routine (someone runs the export, refreshes the workbook, drops it on a share) is not written down anywhere.

## Why it matters
A migration that loses a consumer is a failed migration, even with perfect parity.

## Scope
- `distribution` block, `local_file` and `email` bindings, delivery parity, DLV rules
- Deliveries send the Excel report rendered from the report spec
- Standards plugins for DLV-001 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- SPEC 24 criterion 21 passes; DLV-001 blocks G5 when a distribution entry is unmapped

## Log
<!-- newest first: date, what changed, what is left -->
