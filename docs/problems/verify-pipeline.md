# `verify-pipeline`: There is no single command that proves a migration is correct

- **Status:** in-progress
- **Depends on:** [`transforms`](transforms.md), [`standards`](standards.md), [`pack-framework`](pack-framework.md)
- **SPEC:** 11, 5.10

## Problem
Checks exist in pieces. Agents and humans need one `verify` with ordered steps, clear failures and stored evidence.

## Why it matters
Evidence is what sign-off approves.

## Scope
- Verify pipeline V1 to V7 plus V5b (binding equivalence); evidence writer
- V1 calls `check_standards` (`harness.core.standards`); SEC-003 tests: no secret reaches evidence (assigned by `standards`)

## Solved when
- `uv run harness verify RET-001 --steps V1-V7` is green with both bindings, and V5b shows identical outputs
- A missing column fails V6 with a hint; a failing quality rule fails V7

## Notes
- 2026-12-22 (found while planning `pack-framework`): V1 runs the standards engine and V7 runs pack checks (SPEC 13), so this problem depends on `standards` and `pack-framework` as well.
- From `signoff`: G3 to G6 take the whole `migrations/<ID>/evidence/` folder as default evidence (`harness.core.governance.evidence.default_evidence`), and every approval must cover the default evidence. Once verify writes there, a file added after a gate passed makes that gate's record invalid in `signoff status`, while `signoff check --apply` and the CI guard step back only on changed hashes. Give each gate its own evidence subset, and decide whether new uncovered evidence is a regression.

## Log
<!-- newest first: date, what changed, what is left -->
