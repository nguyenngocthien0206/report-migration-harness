# `operations`: Running many migrations is a program, not a script

- **Status:** open
- **Depends on:** [`deliveries`](deliveries.md), [`monitoring-and-alerting`](monitoring-and-alerting.md), [`uat-and-environments`](uat-and-environments.md)
- **SPEC:** 21, 29

## Problem
Cutover, backfill, incidents, SLOs, cost and decommissioning need repeatable procedures.

## Why it matters
This is what keeps the tenth migration as safe as the first.

## Scope
- Runbooks, backfill, incidents and postmortems, SLO report, FinOps report, decommission plan, `harness cutover|retire`
- Status board with an operations view and wave burn-down

## Solved when
- SPEC 24 criterion 16 passes

## Log
<!-- newest first: date, what changed, what is left -->
