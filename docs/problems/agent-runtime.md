# `agent-runtime`: An agent cannot run a migration end to end safely

- **Status:** in-progress
- **Depends on:** [`parity`](parity.md), [`signoff`](signoff.md), [`industry-packs`](industry-packs.md)
- **SPEC:** 16, 17

## Problem
Everything so far is tooling for a human. An agent needs skills, an MCP server with masking and audit, and guardrails that hold outside build mode.

## Why it matters
This is the point of the whole project.

## Scope
- AGENTS.md Part 2 complete; all Agent Skills; `agent/prompts/migrate.md`
- MCP server (all tools; masking, `ai_usage` enforcement, audit)
- Claude Code adapter for runtime (`.claude/skills` exposure, hooks via `harness guard --hook`, `.mcp.json`); changes to `.claude/settings.json` or `.claude/hooks/` are proposed as patches for the human to apply (D-043)
- Headless runner and batch mode; V10 to V12
- SEC-003 tests: no secret reaches MCP output or the audit log (assigned by `standards`; only ingestion has SEC-003 tests so far)
- Standards plugins for SEC-001 (SPEC 14) with `@rule`, each with passing and failing golden fixtures in `tests/golden/standards/` (assigned by `standards`, which keeps their definitions in the core catalog)

## Solved when
- The MCP tool suite is green, including masking, classification ceiling and write rejection
- The scripted hook test blocks editing an approved oracle outside build mode
- Manual run with `/run-migration RET-001`: Claude Code takes RET-001 from `specified` (with the mart transform removed) to `verified`; the summary is recorded in `PROGRESS.md`
- SPEC 24 criterion 9 passes
- The MCP server refuses data above the `ai_usage` classification ceiling (SPEC 24 criterion 17, moved here from `signoff`)

## Notes
- 2026-12-24 (from `industry-packs`): `industry-packs` stops at `implemented`. Of this problem and `report-layer`, the one that is solved last removes the pending entry of `verified` in `lifecycle.py` and moves the migrations there with G3.
- Verification checkpoint Q-009 (headless CLI flags per agent vendor) is answered here.

## Log
<!-- newest first: date, what changed, what is left -->
- 2026-12-28: plan approved. Owner decisions: mask above the ceiling and refuse what cannot be masked; the manual run ends at green with a request for `verified`; G3 of all eight migrations in one go at the end; prompts, answers and tool calls are logged outside Git. Status in-progress.
