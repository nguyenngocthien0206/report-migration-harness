# `reconciliation`: Totals do not tie out, and nobody can explain the difference

- **Status:** open
- **Depends on:** [`ingestion`](ingestion.md), [`transforms`](transforms.md)
- **SPEC:** 25

## Problem
Row counts drift between source and landing, mart totals differ from staging, and business control figures are checked by hand.

## Why it matters
Finance does not accept "parity passed"; they accept a bridge that explains every number.

## Scope
- Recon engine with L0 (auto-generated after ingestion), L1, L2 with bridges, L4 against control figures
- Break store (`file`), `harness recon run|report`, `harness breaks`
- Verify step V13 (moved from `parity`, owner 2026-12-23)
- Standards plugins for REC-001, REC-003 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- An L0 recon passes after ingestion; `harness demo mutate --gap` produces a break with partition detail
- An L2 bridge explains the difference between staging and mart totals (cancelled and deleted orders) exactly
- An L4 mismatch against a control figure creates a break
- SPEC 24 criterion 12 passes

## Log
<!-- newest first: date, what changed, what is left -->
