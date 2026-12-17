---
name: coverage-check
description: Audit docs/COVERAGE.md against the code and tests - confirm every Full or Render row has passing tests and every Interface row has a stub and documentation.
disable-model-invocation: true
---

1. Read `docs/COVERAGE.md`.
2. For each row, find:
   - the neutral artifact schema in `src/harness/core/schemas/`
   - the bindings registered for that layer (`uv run harness bindings list --json`)
   - the tests that exercise it (grep in `tests/`)
3. Classify each row:
   - `ok`: status matches reality
   - `overclaimed`: the matrix says more than code and tests deliver
   - `underclaimed`
   - `missing`
4. Run the referenced tests for `ok` rows to confirm they pass.
5. Write the result as a table in the reply. Propose matrix corrections as a diff, but do not edit `docs/COVERAGE.md` unless the human asks.
