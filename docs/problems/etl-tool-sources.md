# `etl-tool-sources`: Logic hidden in SSIS packages and Informatica mappings is invisible

- **Status:** open
- **Depends on:** [`legacy-sql-extraction`](legacy-sql-extraction.md), [`transforms`](transforms.md)
- **SPEC:** 5.4, 6.1, 6.5 (needs a `/change-request`)

## Problem
Upstream of the export objects, many estates load and reshape data with ETL tools, not with procedures. The upstream chain stops at the table the tool writes, so its logic is lost.

## Why it matters
A report can match the SQL and still be wrong if a lookup or filter in the ETL package was not migrated.

## Scope
- Extractor `ssis_package`: `.dtsx` XML (data flow sources, lookups, derived columns, conditional splits, destinations, SQL tasks)
- Extractor `informatica_mapping`: PowerCenter XML exports (sources, transformations, targets, expressions)
- Each package or mapping becomes an upstream object with a migration decision (LGC-002) and lineage to the tables it writes
- Expressions are kept verbatim; nothing is executed

## Solved when
- Golden bundles for synthetic SSIS packages and Informatica exports
- An export object whose table is written by a package lists that package in its upstream chain
- LGC-002 fails for a package without a decision

## Notes
- Verify first: the `.dtsx` schema version and the PowerCenter export DTD.

## Log
<!-- newest first: date, what changed, what is left -->
