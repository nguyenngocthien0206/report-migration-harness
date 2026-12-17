---
name: kickoff
description: First session only, read the whole kit and report risks, contradictions, blocking questions and the plan for the first problem before any code.
disable-model-invocation: true
---

You are building **report-migration-harness**, a tool-neutral toolbox that lets AI agents migrate legacy reports to modern data platforms with verifiable evidence, reconciliation, governance, sign-off, monitoring and operations.

Before writing any code:

1. Read, in this order:
   1. `AGENTS.md` and `CLAUDE.md`
   2. `docs/SPEC.md`, all of it
   3. `docs/DECISIONS.md`
   4. `docs/COVERAGE.md`
   5. `docs/problems/README.md` and every problem file
   6. `docs/OPEN_QUESTIONS.md`
   7. `docs/REFERENCES.md`
   8. `docs/examples/README.md` and the examples it lists
   9. `PROGRESS.md`
2. Then reply with, and nothing else yet:
   - a one-paragraph restatement of the goal and the neutrality principle in your own words
   - the five spec points you consider highest risk, and why
   - contradictions or gaps you found between SPEC, DECISIONS, the problems, COVERAGE and the examples (file and section references)
   - problems that look missing, too big for one branch, or with wrong dependencies
   - questions that block `skeleton` or `artifact-validation` (only blocking ones; everything else goes to `docs/OPEN_QUESTIONS.md` later)
   - your plan for the `skeleton` problem as a checklist mapped to its "Solved when" list
3. Wait for my answers. After I approve, tell me to run `git switch -c problem/skeleton`, then run `/solve skeleton`.

Rules that apply all the time:
- The spec wins.
- Do not invent third-party field names, formats or flags: verify them through the `docs-researcher` subagent.
- Never weaken validation or tests to pass.
- Never push.
- Update `PROGRESS.md` whenever a problem changes status.
