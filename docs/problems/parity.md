# `parity`: We cannot prove the new output equals the old one, or say why it does not

- **Status:** solved
- **Depends on:** [`verify-pipeline`](verify-pipeline.md), [`legacy-oracle`](legacy-oracle.md)
- **SPEC:** 5.8, 11.1, Appendix D

## Problem
Comparing two result sets is easy; telling an agent which business rule it got wrong is not.

## Why it matters
Actionable diagnostics are what let an agent fix its own work.

## Scope
- Parity engine (live, emulated, snapshot, workbook_snapshot, postfilter, `legacy_expr`); V9 (V13 moved to `reconciliation`, owner 2026-12-23)
- Hints by Appendix D category
- Wrong-transform goldens for RET-001, including its Excel-located quirk, and the runner that checks every wrong transform (RET-002 and RET-003 moved to `industry-packs`, owner 2026-12-23)
- (stretch) aggregate or bucket-hash parity mode
- Standards plugins for PAR-004 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- `uv run harness verify RET-001` is fully green with committed evidence
- Each wrong transform fails at its intended step with the right hint category
- An invalid accepted difference fails
- SPEC 24 criterion 4 passes for the migrations that exist

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-23: marked solved by the owner, who reviewed the root RET-001 oracle data and parity block.
- 2026-12-23: built. `harness.core.parity` (spec merge with the pack profile and column checks, in-memory compare of SPEC 11.1 steps 4 to 7, accepted differences, Appendix D hints, masked `parity.md` and `diffs/*.csv`, wrong-transform runner); V9 in `harness verify`, also against a non-gating workbook snapshot (SPEC 6.6); PAR-004; 7 RET-001 wrong-transform goldens, each failing at its intended step and hint or rule; root RET-001 extracted, with `legacy.oracle`, `parity` and committed evidence (4 comparisons, all matched; status stays `inventoried`). Outside this problem's modules: mode `emulated` uses the environment's DuckDB address, and `legacy_filter` applies in mode `workbook_snapshot`, as Q-075 says. CI gets a `tests/parity` part. spec-guardian blocked once (`--steps V9` false green, exit 2 without a `parity` block, no workbook snapshot comparison) plus minors; all fixed with tests. Q-082 to Q-087. Left: the bucket-hash mode (stretch), RET-002/003 goldens (`industry-packs`), pushing `legacy_filter` into the legacy SQL (Q-075).
- 2026-12-23: plan approved. Owner decisions: V13 moves to `reconciliation`; parity writes the wrong-transform goldens of RET-001 and the runner, RET-002 and RET-003 come with their reference solutions in `industry-packs`; RET-001 at the root is extracted, gets `legacy.oracle` and `parity`, and its verify evidence is committed while it stays `inventoried` (the owner reviews the oracle data and the parity block in the PR). Status in-progress.
