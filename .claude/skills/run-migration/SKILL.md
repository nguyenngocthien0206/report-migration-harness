---
name: run-migration
description: Run one report migration under the runtime guardrails, in a checkout that is not in build mode, until verify is green or a human has to decide.
disable-model-invocation: true
argument-hint: <migration ID, e.g. RET-001>
---

First check the mode: read `.claude/settings.local.json` (if it exists) with your file reader, because the hook stops a shell command that names it, and look at the environment variable `HARNESS_MODE` in the shell. If either says `build`, stop and tell the user to run `.claude/mode.sh runtime` in a terminal in this worktree and start a new conversation, because build mode unlocks oracles and makes the test meaningless.

Migrate $ARGUMENTS following AGENTS.md Part 2 and `agent/prompts/migrate.md`.
- Start with the `migration-orient` skill and `harness state show $ARGUMENTS`. The skill names the one for each next step.
- Read context and data with the MCP tools of the server `harness`, or with the `harness` command. If the server is not connected, say so before you go on. Do not open `.local/` or databases directly: the MCP tools mask what you may not see, a shell does not.
- Write only neutral artifacts.
- Read both the object bundle and every workbook bundle; logic found in Excel (formulas, pivot filters, Power Query, VBA, manual lookup sheets) is business logic until the owner says otherwise.
- Before G4, author the report spec that replaces each workbook and make V14 green.
- Move the migration yourself only to a state without a gate: `harness state set $ARGUMENTS <state> --by agent:<name>`. When the next state needs a gate and its checks pass, commit your work with the evidence, call `request_state_change`, and stop.
- Stop after two failed verify runs with the same symptom.

At the end, write a summary for the owner in your reply: what you built, how many verify runs it took and what each red one was, what you are not sure about, and what the owner has to decide. The hypotheses go to `analysis.md` under "Parity diagnosis log".
