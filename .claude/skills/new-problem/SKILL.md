---
name: new-problem
description: Draft a new problem file in docs/problems for the human to approve - problem, why it matters, scope, solved when, dependencies.
disable-model-invocation: true
argument-hint: <what hurts, in a sentence>
---

Draft a new problem from: $ARGUMENTS

If nothing was described, ask what hurts and stop.

1. Read `docs/problems/README.md` and the existing problem files. If an existing problem already covers this, say which one and propose a scope change to it instead.
2. Choose a short, stable kebab-case slug that names the problem area (no numbers).
3. Draft `docs/problems/<slug>.md` in the same format as the others:
   - title line: `` # `<slug>`: <the problem as a statement of what hurts> ``
   - Status `open`, Depends on, SPEC references
   - Problem, Why it matters, Scope, Solved when (runnable checks), Notes if needed, empty Log
4. If the problem needs a SPEC or DECISIONS change, say so and point to `/change-request`; do not edit those files.
5. Show the draft and the new index row, and wait for approval before writing the file and updating `docs/problems/README.md`.
