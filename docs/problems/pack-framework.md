# `pack-framework`: Domain knowledge cannot be packaged and reused

- **Status:** in-progress
- **Depends on:** [`artifact-validation`](artifact-validation.md)
- **SPEC:** 15.1 to 15.3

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
