@AGENTS.md

## Claude Code specifics

### Session start
- Read `PROGRESS.md` and the problem in progress in `docs/problems/` before doing anything else.
- The human sets the mode with `.claude/mode.sh build|runtime|spec-on|spec-off` (stored in `.claude/settings.local.json`, works in the terminal and in the VS Code extension). Never try to change modes, settings or hooks yourself. In build mode the protect-paths hook allows editing demo oracles and fixtures that you are creating; `docs/SPEC.md` and `docs/DECISIONS.md` stay protected in every mode.

### How to work
- Work problem by problem with `/solve <slug>`; there are no numbered milestones. Use plan mode for the plan step and wait for approval before writing code.
- Delegate:
  - `test-engineer` subagent: write acceptance and negative tests.
  - `docs-researcher` subagent: verify current external formats and APIs (ODCS/ODPS schemas, Ossie, MetricFlow syntax, dbt, dlt, Soda, Lakeflow Connect bundles, Fabric Copy job definitions, Airflow, OpenLineage, Terraform, agent CLI flags), and record them in `docs/REFERENCES.md` with retrieval dates.
  - `pack-sme` subagent: draft industry pack content.
  - `spec-guardian` subagent: review every problem before you report it solved.
- Use `/checkpoint` at the end of a problem or before your context gets long.
- User-invoked commands: `/kickoff` (first session), `/next-problem`, `/solve <slug>`, `/new-problem <what hurts>`, `/resume`, `/checkpoint`, `/coverage-check`, `/change-request <change>`, `/run-migration <ID>` (after `agent-runtime` is solved, never in build mode).
- Use `/coverage-check` after solving `transforms`, `industry-packs`, `report-layer`, `operations` and `docs-and-ci` to keep `docs/COVERAGE.md` honest.
- Keep `PROGRESS.md` current. It is the memory between sessions.

### Guardrails
- Never `git push`. Never commit secrets or `.env*`.
- If a hook blocks an edit, do not work around it (no shell redirects, no `sed -i` on protected paths). Explain why you needed the change and ask.
- If a spec detail is impossible or contradicts an official schema, stop, add an entry to `docs/OPEN_QUESTIONS.md`, and propose the smallest spec change in your summary.
