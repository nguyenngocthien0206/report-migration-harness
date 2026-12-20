# `legacy-sql-extraction`: Business logic hidden in SQL Server views, procedures and ETL chains is invisible

- **Status:** in-progress
- **Depends on:** [`legacy-estate`](legacy-estate.md), [`artifact-validation`](artifact-validation.md)
- **SPEC:** 6.1 to 6.3, 5.4

## Problem
Export objects carry filters, rounding, status mappings and upstream ETL procedures that nobody documented. Reading them by hand does not scale and misses procedural tricks (temp tables, dynamic SQL).

## Why it matters
You cannot migrate logic you have not found.

## Scope
- `sqlserver_object` extractor: parameters, result sets, procedural features, reads and writes, dependencies, upstream ETL chain, role classification
- `harness inventory scan --source sqlserver`, `harness inventory plan --create`, `harness extract <ID>`
- `inventory/plan.yaml` with its schema. People complete title, pack, owner, reviewers, priority and regulatory there before `--create` (SPEC 6.1, D-050)
- Live catalog scan permissions handled as in SPEC 6.1 (warnings, never failures)
- Stub extractors: ssrs, crystal, oracle_reports, bo, cognos, microstrategy, access; `manual` extractor

## Solved when
- The inventory classifies export, ETL and helper objects and flags at least 2 retire candidates
- `uv run harness extract <ID>` matches golden object bundles for all 8
- The TEL-002 upstream ETL procedure is detected and attached as `legacy.upstream`
- Every migration that `harness inventory plan --create` scaffolds passes `harness lint`

## Log
<!-- newest first: date, what changed, what is left -->
