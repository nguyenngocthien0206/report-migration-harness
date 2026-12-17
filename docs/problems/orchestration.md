# `orchestration`: Pipelines are wired by hand in one scheduler

- **Status:** open
- **Depends on:** [`transforms`](transforms.md), [`reconciliation`](reconciliation.md)
- **SPEC:** 5.7

## Problem
Run order, retries and schedules must be a neutral pipeline spec rendered to any orchestrator.

## Why it matters
Otherwise the scheduler becomes the lock-in.

## Scope
- Pipeline specs; orchestration `local` (full) and `airflow`, `databricks_jobs`, `fabric_pipeline` (render only) with structural equivalence

## Solved when
- `local` runs the demo pipeline end to end
- The orchestration golden suite is green

## Log
<!-- newest first: date, what changed, what is left -->
