# `pack-framework`: Domain knowledge cannot be packaged and reused

- **Status:** solved
- **Depends on:** [`artifact-validation`](artifact-validation.md)
- **SPEC:** 14 (PCK-001 to PCK-003), 15.1 to 15.4, 19 (`packs.yml`), Appendix A (`harness.columnMap`); D-053, D-054

## Problem
Metric definitions, glossary terms, checks and parity profiles would be copied from project to project with no versioning.

## Why it matters
Packs are how a migration starts from known-good definitions instead of a blank page.

## Scope
- Pack loader, resolver, `packs.lock`; `harness packs list|lock`
- `packs/core`: generic glossary, currency/timezone/non-negative/date-continuity checks, parity profiles

## Solved when
- `uv run harness packs lock` is stable
- PCK rules pass on `packs/core`

## Notes
- 2026-12-22, plan agreed with the owner: resolver, `packs.lock` and `harness packs list|lock`; PCK-001 and PCK-002 in `harness lint`, PCK-003 in the guard; harness-owned formats for glossary, checks and parity profiles; `packs/core` 1.0.0 with a generic glossary, four checks and three parity profiles. Running fixtures through semantic bindings belongs to `semantic-layer`, running checks in V7 to `verify-pipeline`.

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-22: marked solved by the owner.
- 2026-12-22: built the resolver (SemVer, npm/Cargo caret and tilde, bare versions refused, Q-052), `packs.lock` and `harness packs list|lock [--check]`; formats for glossary, pack checks and parity profiles; PCK-001 (provides against files, glossary count, check SQL through the canonical check, `id_prefix`), PCK-002 (three distinct own fixtures and `edge_cases`, Q-050), PCK-003 in the guard after the label downgrade and in `packs.yml`; `packs/core` 1.0.0 stable, reviewed by the owner; example project slice, docs EN/VI. Owner's change request on this branch: D-053 (pack coverage, clean-room sources, `id_prefix`, eight new problems) and D-054 (`columnMap` constants). spec-guardian passed with follow-ups; fixed in code: duplicate or borrowed fixtures, `parameters` and `unit` in PCK-003, ignored files in the lock hash, migration ids against `id_prefix`, prefixes that are rule families, examples of every check run in tests. The owner's SPEC fixes from the review are in too: pack count in D-053, the 10-metric minimum only for new packs, `CST` for construction, group names from ISIC Rev. 5 and NAICS 2022 (Q-053), global criteria at the 8 demo migrations; two new problem slugs renamed to match. A second spec-guardian pass found a pack that is its own Git repository hashed as empty, migrations of packs without a prefix, and project rule families; fixed with tests. Full suite: 6238 passed, 37 skipped (SQL Server image not pulled). Left: `columnMap` keys against reference entities (`semantic-layer`); SPEC 15.4.1 group-name wording and four new slugs wait for the next change request.
