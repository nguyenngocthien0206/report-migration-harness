---
name: checkpoint
description: Save progress before a break or when context is getting long - run checks, update PROGRESS.md, summarize what is next.
disable-model-invocation: true
---

1. Run `uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest -q`. Capture pass/fail counts; do not fix anything in this step.
2. Update `PROGRESS.md`:
   - **Current focus:** problem slug, sub-step, the next concrete action
   - **Session log** (newest first): date, what changed (files and modules), check results, blockers
   - open questions added, items needing SME review, known gaps
3. Commit with message `chore(progress): checkpoint <problem slug>` if the working tree has only intended changes. Never push.
4. Reply with a five-line summary: where we are, check status, the next action, blockers, anything the human must decide.
