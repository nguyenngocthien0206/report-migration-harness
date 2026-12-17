# `pack-framework`: Domain knowledge cannot be packaged and reused

- **Status:** open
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

## Log
<!-- newest first: date, what changed, what is left -->
