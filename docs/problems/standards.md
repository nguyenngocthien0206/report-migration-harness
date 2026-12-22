# `standards`: Organization rules live in people's heads

- **Status:** in-progress
- **Depends on:** [`artifact-validation`](artifact-validation.md)
- **SPEC:** 14

## Problem
Naming, modeling, SQL style, security and documentation rules are not machine-checkable, so reviews are inconsistent and agents cannot self-check.

## Why it matters
Agents need a fast, precise "no" with a rule ID and a fix hint.

## Scope
- `standards/` with every rule in SPEC 14
- Engine with `@rule` plugins; text, json and sarif output; waivers with expiry; layer attribution

## Solved when
- `uv run harness standards check tests/fixtures/examples` passes
- Every rule has passing and failing golden fixtures
- An expired waiver fails; layer attribution is shown
- SPEC 24 criterion 6 passes
- GOV-002 and GOV-003 pass (SPEC 24 criterion 17, moved here from `signoff`)

## Log
<!-- newest first: date, what changed, what is left -->
