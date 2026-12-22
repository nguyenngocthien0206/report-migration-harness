# `standards`: Organization rules live in people's heads

- **Status:** in-progress
- **Depends on:** [`artifact-validation`](artifact-validation.md)
- **SPEC:** 14

## Problem
Naming, modeling, SQL style, security and documentation rules are not machine-checkable, so reviews are inconsistent and agents cannot self-check.

## Why it matters
Agents need a fast, precise "no" with a rule ID and a fix hint.

## Scope
- `standards/` with every rule in SPEC 14 defined in the core catalog; rules that need the engine of a later problem are checked there (listed in the catalog with `checked_by` and in that problem's scope)
- Engine with `@rule` plugins; text, json and sarif output; waivers with expiry; layer attribution

## Solved when
- `uv run harness standards check tests/fixtures/examples` passes
- Every rule has passing and failing golden fixtures
- An expired waiver fails; layer attribution is shown
- SPEC 24 criterion 6 passes
- GOV-002 and GOV-003 pass (SPEC 24 criterion 17, moved here from `signoff`)

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-22: built `harness standards check|list`, the core catalog of every SPEC 14 rule, layers (org > `pack:*` > core), waivers with expiry, text/json/SARIF output, the static plugins, SQL-001 through the `sqlfluff` extra, CON-012 in the guard, `standards.yml` with the SARIF upload, docs EN/VI, Q-054 and Q-055, and golden pass/fail cases per plugin. Rules that need a later engine are listed in the catalog with their owner and added to that problem's scope. The repository root passes with two owner-approved waivers that expire on 2027-03-31 (CON-010 until `legacy-oracle` adds `migratedFrom`, NAM-003 on `land.sales.sales_order.order_date`); CI checks the example project on 2026-12-22 and the root on the real day. `verify-pipeline` calls the engine for V1; MCP tools come with `agent-runtime`.
