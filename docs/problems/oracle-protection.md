# `oracle-protection`: Nothing stops an agent from editing the truth it is graded against

- **Status:** in-progress
- **Depends on:** [`artifact-validation`](artifact-validation.md)
- **SPEC:** 9, 16.4, Appendix C

## Problem
There is no migration state machine and no record of which files are approved oracles. An agent that fails parity could "fix" the legacy contract or the fixture instead of its own SQL.

## Why it matters
Parity is only meaningful if the oracle cannot move.

## Scope
- `harness state show|set` with gate checks (gates wired to sign-off records once `signoff` is solved)
- `oracle_hash`; `harness guard --base` and `--hook --path` (state-aware). The hook already delegates to it; any change to `.claude/hooks/` is proposed as a patch for the human to apply, because the agent cannot edit its own guardrails (D-043)
- Mode resolution shared with the hooks: environment first, then `.claude/settings.local.json` `env`

## Solved when
- Unit tests: guard with and without label; a changed oracle hash is detected; build vs runtime mode
- The hook protocol test in `tests/hooks/` passes (`guard-hook-ok` / `guard-hook-block`)
- SPEC 24 criterion 8 passes

## Log
<!-- newest first: date, what changed, what is left -->
