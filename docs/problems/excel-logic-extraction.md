# `excel-logic-extraction`: Business logic hidden in Excel workbooks is invisible

- **Status:** open
- **Depends on:** [`legacy-estate`](legacy-estate.md), [`artifact-validation`](artifact-validation.md)
- **SPEC:** 5.4.1, 6.4, 39

## Problem
The numbers users trust were shaped after export: ROUND columns, pivot filters, Power Query time shifts, VBA dedupes, VLOOKUPs into hand-kept sheets.

## Why it matters
This is the most common reason a migrated report "does not match".

## Scope
- `excel_workbook` extractor: data sources, pivots, formula patterns, Power Query M, VBA listing (never executed), snapshots
- `.xls` conversion with LibreOffice headless in a sandbox, original hash kept
- Workbook to export object linking
- `harness workbook recompute` for pivots

## Solved when
- Golden workbook bundles for all 8 match
- Every Excel-located quirk in SPEC 15.5 is present in the workbook bundle with its location
- Pivot recompute from snapshots equals the cached pivot values
- All 8 workbooks are linked to their export objects

## Log
<!-- newest first: date, what changed, what is left -->
