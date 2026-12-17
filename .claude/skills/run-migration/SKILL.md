---
name: run-migration
description: After the agent-runtime problem is solved, in a separate worktree without HARNESS_MODE=build, let the agent run one demo migration under runtime guardrails.
disable-model-invocation: true
argument-hint: <migration ID, e.g. RET-001>
---

First check the mode: read `.claude/settings.local.json` (if it exists) and the environment variable `HARNESS_MODE`. If either says `build`, stop and tell the user to run `.claude/mode.sh runtime` in a terminal in this worktree and start a new conversation, because build mode unlocks oracles and makes the test meaningless.

Migrate $ARGUMENTS following AGENTS.md Part 2.
- Start with the `migration-orient` skill and `harness state show $ARGUMENTS`.
- Use only the harness MCP tools and CLI to read context, query data and verify.
- Write only neutral artifacts.
- Read both the object bundle and every workbook bundle; logic found in Excel (formulas, pivot filters, Power Query, VBA, manual lookup sheets) is business logic until the owner says otherwise.
- Before G4, author the report spec that replaces each workbook and make V14 green.
- Stop when you reach the next gated state or after two failed verify runs with the same symptom. Then write a summary for the owner in `analysis.md` and in your reply.
