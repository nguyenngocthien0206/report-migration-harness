# `verify-pipeline`: There is no single command that proves a migration is correct

- **Status:** open
- **Depends on:** [`transforms`](transforms.md)
- **SPEC:** 11, 5.10

## Problem
Checks exist in pieces. Agents and humans need one `verify` with ordered steps, clear failures and stored evidence.

## Why it matters
Evidence is what sign-off approves.

## Scope
- Verify pipeline V1 to V7 plus V5b (binding equivalence); evidence writer

## Solved when
- `uv run harness verify RET-001 --steps V1-V7` is green with both bindings, and V5b shows identical outputs
- A missing column fails V6 with a hint; a failing quality rule fails V7

## Log
<!-- newest first: date, what changed, what is left -->
