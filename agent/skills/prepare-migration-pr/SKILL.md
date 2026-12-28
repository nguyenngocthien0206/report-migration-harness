---
name: prepare-migration-pr
description: Finish a piece of work on a migration by checking it, asking for the next state and writing the pull request for the reviewers. Use when verify is green or when you stop and hand over to a human.
---

# Prepare the pull request

The reader did not follow your work. They want to know what changed, whether it is right, and what they
have to decide.

## Check
1. `harness verify <ID>`: every step passes on the files as they are now.
2. `harness lint`, `harness standards check` and `harness guard --base main` pass. If `guard` names a file,
   undo that change; you may not edit it.
3. `analysis.md` is up to date, the diagnosis log included.
4. Commit in small steps, the evidence included: `feat(<ID>): ...`. Never push and never rewrite history.

## Ask for the next state
Call `request_state_change` with the migration, the state and a reason of two or three sentences. It writes
a request and changes nothing. A human signs the gate and moves the state.

## Pull request text

```markdown
## What changes
<two or three sentences: which report, what replaces it>

## Is it right?
<verify: steps and cases, with rows compared; reconciliations; what was not checked>

## Rules worth a look
<the business rules that surprised you, with their place in the legacy>

## Decisions for you
<open questions, assumptions, proposed accepted differences; "none" when there are none>

## How to check it yourself
<the exact commands>
```

## Be honest
- A step that was skipped is not green. Say why it was skipped.
- When you stopped early, say so in the first sentence, with what is ruled out and what you suggest.
