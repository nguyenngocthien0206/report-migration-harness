# `catalog-and-lineage`: Nobody can find the data or see where it came from

- **Status:** open
- **Depends on:** [`transforms`](transforms.md)
- **SPEC:** 18, 26.4

## Problem
Contracts, products and lineage exist as files; they must be visible in a catalog and as OpenLineage events.

## Why it matters
Discovery and impact analysis depend on it.

## Scope
- OpenLineage emission (file transport); static lineage export
- Catalog: `file` and `datahub` (self-hosted quickstart, `catalog` profile): push products, contracts and lineage, read back; `openmetadata` stub
- Opt-in `catalog` profile in `demo/docker-compose.yml` (DataHub quickstart), pinned in `demo/images.lock` (moved from `legacy-estate`)

## Solved when
- Lineage for RET-001 is complete from source table to report
- DataHub round trip passes when the `catalog` profile is up
- OpenLineage events are emitted for ingestion, transform and recon runs (SPEC 24 criterion 17, moved here from `signoff`)

## Log
<!-- newest first: date, what changed, what is left -->
