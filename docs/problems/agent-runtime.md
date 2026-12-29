# `agent-runtime`: An agent cannot run a migration end to end safely

- **Status:** solved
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
- 2026-12-29: the owner marked it solved.
- 2026-12-29: the test run after G3 found that `harness agent prepare` copied the G3 record without the evidence that it approves, so a rehearsal of a `verified` migration started red. Later sign-offs stay out of the copy now.
- 2026-12-29: the owner ran `/run-migration RET-001` in a copy. Claude Code wrote the mart and reached V1 to V14 green in three verify runs, one of them red (summary in `PROGRESS.md`). The owner signed G3, and all eight migrations are `verified`. Nothing of the scope is left.
- 2026-12-29: everything of the scope is built.
  - V10 to V12, and the entry criteria of `verified`.
  - The MCP server with all tools of SPEC 16.3, masking, the `ai_usage` policy (approved by the owner) and the audit log; SEC-001 and the tests of SEC-003.
  - `AGENTS.md` Part 2, 12 skills, `agent/prompts/migrate.md`, the Claude Code adapter, `docs/en|vi/agent-guide.md`.
  - `harness agent prepare|run|batch`.
  - Six spec-guardian reviews. Most findings were ways to read a masked value through SQL, a build or an error message; each is fixed with a test. What masking does not stop is in Q-139 and Q-140.
  - Left: the manual run of RET-001 and G3 of all eight migrations, both by the owner.
- 2026-12-28: plan approved. Owner decisions: mask above the ceiling and refuse what cannot be masked; the manual run ends at green with a request for `verified`; G3 of all eight migrations in one go at the end; prompts, answers and tool calls are logged outside Git. Status in-progress.
