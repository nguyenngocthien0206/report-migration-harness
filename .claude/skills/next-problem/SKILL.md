---
name: next-problem
description: List problems that are ready to solve (dependencies solved) and recommend one with a reason. Does not start work.
disable-model-invocation: true
---

1. Read `docs/problems/README.md`, the status line of every file in `docs/problems/`, and `PROGRESS.md`.
2. If any problem is `in-progress`, say so first and ask whether to continue it with `/solve <slug>` or `/resume`.
3. List the problems whose dependencies are all `solved` (or have none) and whose status is `open`, as a table: slug, one-line statement, size (S, M, L from the scope), what it unblocks.
4. Recommend one, in at most 5 lines:
   - why now (what it unblocks, what risk it retires early)
   - the riskiest "Solved when" bullet
   - external facts to verify first
5. Give the commands to start it:
   ```
   git switch -c problem/<slug>
   /solve <slug>
   ```
   Do not create the branch or start work yourself.
