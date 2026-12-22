# `bi-tool-sources`: Logic hidden in Power BI and Tableau reports is invisible

- **Status:** open
- **Depends on:** [`excel-logic-extraction`](excel-logic-extraction.md), [`semantic-layer`](semantic-layer.md)
- **SPEC:** 5.4.1, 6.5, 39, 40 (needs a `/change-request`)

## Problem
Many legacy reports are Power BI or Tableau files over the export objects. Their measures (DAX), calculated fields, filters and Power Query steps hold business logic that nobody reads.

## Why it matters
Like Excel workbooks, they are where a migration silently changes numbers.

## Scope
- Extractor `powerbi_report`: PBIP / `.pbix` model (tables, relationships, DAX measures, calculated columns, Power Query M, visual filters)
- Extractor `tableau_workbook`: `.twb` / `.twbx` XML (data sources, calculated fields, filters, LOD expressions)
- Presentation items with refs, as for workbooks (Q-066), and links to export objects as in SPEC 6.1
- Nothing is refreshed or executed

## Solved when
- Golden bundles for synthetic Power BI and Tableau files
- Every measure, calculated field and filter is a presentation item with a location
- Each file is linked to its export object

## Notes
- Verify first: the PBIP folder format and the TWB XML schema; licences of any library used.

## Log
<!-- newest first: date, what changed, what is left -->
