---
name: resume
description: Resume work in a new session or after context compaction, read progress, check the real state with git and acceptance commands, report and continue.
disable-model-invocation: true
---

Resume work on report-migration-harness.
1. Read `AGENTS.md`, `PROGRESS.md`, and the problem marked `in-progress` in `docs/problems/` plus the SPEC sections it references.
2. Run `git status`, `git log --oneline -15`, and the "Solved when" commands of the problem in progress to see the true current state (do not trust memory).
3. Tell me in at most 10 lines:
   - where we are
   - what passes and what fails
   - the next concrete action

Then continue with the `/solve` procedure from the right step.
