# `oracle-protection`: Nothing stops an agent from editing the truth it is graded against

- **Status:** solved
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
- 2026-12-17: marked solved by the owner.
- 2026-12-17, second spec-guardian review: pass with follow-ups. Fixed with tests: a path written as `./...` in an approved manifest left that file unprotected, `legacy/` could be a link, and `.DS_Store` could be named as the emulation.
- 2026-12-17, spec-guardian review: it found two ways around the guard (moving back in a pull request of its own, and a recon file that overrides a generated one). Fixed both, the four major findings (changed oracle approved by the next gate, retargeted pull requests, duplicate ids, emulation outside `legacy/`) and the minor ones, with tests that fail on the old code. Left for the owner: two hook settings and the GitHub branch rules, listed in `PROGRESS.md`.
- 2026-12-17, built: `oracle_hash` (D-046), `harness guard --base` and `--hook --path`, `harness state show|set`, rule `V2/oracle`, shared mode resolution, `.github/workflows/guard.yml`, docs in both languages. Gates stay closed until `signoff`.
