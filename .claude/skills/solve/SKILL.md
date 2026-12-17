---
name: solve
description: Solve one problem from docs/problems end to end - plan, tests, implement, verify, review, record. Invoke as /solve legacy-oracle.
disable-model-invocation: true
argument-hint: <problem slug>
---

Solve problem **$ARGUMENTS** from `docs/problems/$ARGUMENTS.md`. If no slug was given, run the `/next-problem` procedure instead and stop.

1. **Load context**
   - Read `PROGRESS.md`, `docs/problems/$ARGUMENTS.md`, and every SPEC section it references (follow section numbers).
   - Read the related rows in `docs/COVERAGE.md` and the decisions they rely on in `docs/DECISIONS.md`.
   - Check that every problem in "Depends on" has status `solved`. If one does not, stop, name it, and ask whether to solve that first or to proceed with a minimal interface noted in the problem log.
   - Check the branch: it should be `problem/$ARGUMENTS`. If not, tell the human the command to create it and stop.
2. **Plan (plan mode)**
   - Restate the problem in two sentences and say how you will know it is solved.
   - List deliverables as files and modules; map each "Solved when" bullet to tests.
   - List the external facts you need (formats, APIs, flags) and who verifies them.
   - Note risks and what is explicitly out of scope. If the problem is too big for one branch, propose splitting it into new problems (`/new-problem`) instead of half-solving it.
   - Wait for human approval of the plan, then set the problem status to `in-progress`.
3. **Verify external facts.** Delegate to the `docs-researcher` subagent for anything third-party. Do not code against an unverified format.
4. **Tests first.** Delegate to the `test-engineer` subagent to write the acceptance, golden, conformance and negative tests for the "Solved when" list. They should fail now.
5. **Implement** in small commits (conventional messages, scope = slug, e.g. `feat(legacy-oracle): ...`). Keep `harness.core` free of tool imports. For domain content, delegate drafts to the `pack-sme` subagent.
6. **Run checks**
   - every command in "Solved when"
   - `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports && uv run pytest`

   Fix until green. Never weaken a test, schema or rule to pass; if the spec is impossible, record an open question and ask.
7. **Review.** Delegate to the `spec-guardian` subagent. Address every blocker and major finding, then re-run the checks.
8. **Record**
   - Append to the problem's "Log": date, what was built, what is left.
   - If solving it revealed new problems, draft them with `/new-problem` and list them for the human.
   - Update `PROGRESS.md` (status table, decisions taken within the spec's freedom, open questions added, items needing review, known gaps).
   - Do not set the status to `solved` yourself. Summarize for the human in under 15 lines, including the exact "Solved when" commands and their results, and ask them to mark it solved.
