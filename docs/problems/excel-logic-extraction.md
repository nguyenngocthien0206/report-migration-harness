# `excel-logic-extraction`: Business logic hidden in Excel workbooks is invisible

- **Status:** solved
- **Depends on:** [`legacy-estate`](legacy-estate.md), [`artifact-validation`](artifact-validation.md)
- **SPEC:** 5.4.1, 6.4, 39

## Problem
The numbers users trust were shaped after export: ROUND columns, pivot filters, Power Query time shifts, VBA dedupes, VLOOKUPs into hand-kept sheets.

## Why it matters
This is the most common reason a migrated report "does not match".

## Scope
- `excel_workbook` extractor: data sources, pivots, formula patterns, Power Query M, snapshots
- VBA detection, and modules read from the text a person exported; macros are never read from the workbook or executed (D-049). To verify first: how to detect VBA in `.xlsm` and `.xls`
- `.xls` conversion with LibreOffice headless in a sandbox, original hash kept
- Workbook to export object linking
- `harness workbook recompute` for pivots
- Standards plugins for PRS-001, LGC-003 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- Golden workbook bundles for all 8 match
- Every Excel-located quirk in SPEC 15.5 is present in the workbook bundle with its location
- A workbook with VBA but no exported text, and no disposition for its VBA, fails PRS-001
- A workbook whose VBA cannot be ruled out is reported as containing VBA
- Pivot recompute from snapshots equals the cached pivot values
- All 8 workbooks are linked to their export objects

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-22: built the `excel_workbook` extractor (OOXML parts with stdlib XML, openpyxl for cells, MS-QDEFF Power Query, VBA detection on the original and modules from exported text, `.xls` through LibreOffice with macros off), workbook linking in `inventory scan --workbooks`, workbook bundles in `harness extract`, `harness workbook extract|recompute`, PRS-001 and LGC-003. Goldens for the 8 workbooks reviewed against a hand-written quirk table. spec-guardian passed with follow-ups; the three majors (extract needed the `excel` extra and an inventory, recompute passed for nothing) and the minors on damaged parts, undated workbooks and CI without LibreOffice are fixed with tests; Q-067 to Q-074 record the rest. The owner aligned the example `bundle.yaml` with the code (Q-072): the example and its fixture record the new `oracle_hash`; the fixture `evidence/summary.json` keeps the hash it was verified with, because G3 binds it. Marked solved by the owner. Left: object-bundle items of PRS-001 (Q-071, `report-layer`), the MKT-001 golden on LibreOffice 24.2 in CI.
- 2026-12-22: plan approved. Owner decisions: `.xlsb` rejected per D-040 (Q-064); LibreOffice installed locally and in a CI part `tests/workbooks`, `.xls` tests skip without `soffice`; LGC-003 reads `covers` in `tests/golden/wrong_transforms/<ID>/*.yaml` (Q-065); `olefile` moves to the `excel` extra. Status in-progress.
