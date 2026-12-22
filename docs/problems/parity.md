# `parity`: We cannot prove the new output equals the old one, or say why it does not

- **Status:** open
- **Depends on:** [`verify-pipeline`](verify-pipeline.md), [`legacy-oracle`](legacy-oracle.md)
- **SPEC:** 5.8, 11.1, Appendix D

## Problem
Comparing two result sets is easy; telling an agent which business rule it got wrong is not.

## Why it matters
Actionable diagnostics are what let an agent fix its own work.

## Scope
- Parity engine (live, emulated, snapshot, workbook_snapshot, postfilter, `legacy_expr`); V9 and V13
- Hints by Appendix D category
- Wrong-transform goldens for RET-001 to RET-003, including Excel-located quirks
- (stretch) aggregate or bucket-hash parity mode
- Standards plugins for PAR-004 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- `uv run harness verify RET-001` is fully green with committed evidence
- Each wrong transform fails at its intended step with the right hint category
- An invalid accepted difference fails
- SPEC 24 criterion 4 passes for the migrations that exist

## Log
<!-- newest first: date, what changed, what is left -->
