# `sap-hana-source`: Logic hidden in SAP HANA calculation views and SQLScript is invisible

- **Status:** open
- **Depends on:** [`legacy-oracle`](legacy-oracle.md), [`legacy-sql-extraction`](legacy-sql-extraction.md)
- **SPEC:** 5.3, 5.4, 6.1, 6.2, 6.6, 10 (needs a `/change-request`)

## Problem
SAP HANA keeps report logic in graphical calculation views (XML), SQLScript procedures and table functions. The harness has no reader for any of them, and sqlglot has no HANA dialect.

## Why it matters
SAP estates are large and their logic is the hardest to see from outside.

## Scope
- Extractor `hana_object`: calculation views from their XML definitions (projections, joins, unions, aggregations, calculated columns, input parameters, filters), SQLScript procedures and table functions, `SYS.OBJECT_DEPENDENCIES`
- A HANA SQL reader in `harness.core.sql` for the subset found in the estate; what it cannot read is `parse_status: partial`, never guessed
- Usage from `M_SQL_PLAN_CACHE` / `M_EXPENSIVE_STATEMENTS` where readable
- Oracle: `live` read-only and `snapshot`; `emulated` only for objects the reader translates completely
- Synthetic calculation views as files (no HANA server needed for extraction tests)

## Solved when
- Golden bundles for the synthetic calculation views and procedures
- Every node type of the synthetic views is in the bundle with its location
- An object the reader cannot translate is `partial` with `needs_human_review`

## Notes
- Verify first: the calculation view XML format (no public schema may exist), HANA Express or Cloud trial availability for `live` tests, licences.
- Probably two branches: calculation views first, SQLScript second.

## Log
<!-- newest first: date, what changed, what is left -->
