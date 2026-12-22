# `oracle-otbi-source`: Logic hidden in Oracle Fusion OTBI analyses and BI Publisher reports is invisible

- **Status:** open
- **Depends on:** [`legacy-oracle`](legacy-oracle.md), [`excel-logic-extraction`](excel-logic-extraction.md)
- **SPEC:** 5.3, 5.4, 6.5, 6.6, 39 (needs a `/change-request`)

## Problem
Oracle Fusion Applications have no database a migration can query. Report logic lives in OTBI analyses (logical SQL over subject areas), BI Publisher data models and their filters, prompts and formulas.

## Why it matters
Fusion customers moving reporting to a lakehouse need the same evidence as database estates, from a SaaS source.

## Scope
- Extractor `otbi`: analyses and BI Publisher reports from exported catalog archives; logical SQL, columns, filters, prompts, calculated columns, data model SQL; presentation items with refs (like workbook items, Q-066)
- Data: BICC extracts or BI Publisher output as `snapshot` oracles; `live` through the documented report web services, read-only
- Mapping from subject-area columns to the extracted data (a reviewed file, since logical SQL does not name tables)

## Solved when
- Golden bundles for synthetic catalog exports
- Every filter, prompt and calculated column of the synthetic analyses is a presentation item with a location
- A `snapshot` oracle from a synthetic BICC extract equals its golden

## Notes
- Verify first: the catalog archive format, BICC and BI Publisher web service APIs, and terms of use for automated access.
- Resembles the report-tool stubs (SSRS, BusinessObjects, Cognos) of SPEC 6.5.

## Log
<!-- newest first: date, what changed, what is left -->
