---
name: change-request
description: Propose a scope or decision change across SPEC, DECISIONS, problems, COVERAGE and examples without implementing it.
disable-model-invocation: true
argument-hint: <describe the change>
---

Change request: $ARGUMENTS

If no change was described, ask for it and stop.

Do not implement yet.
1. Find every SPEC section, decision, problem file, coverage row, example, standard rule and test affected.
2. Propose:
   - an exact diff for `docs/SPEC.md`, plus a new superseding entry for `docs/DECISIONS.md` (never edit old entries)
   - problem, coverage and example updates (new problems drafted in the `/new-problem` format)
   - the migration impact on already built code
3. Wait for approval. The user will then run `.claude/mode.sh spec-on` in a terminal so you can apply the spec changes (and `.claude/mode.sh spec-off` afterwards), and you will apply the rest in a dedicated commit.
