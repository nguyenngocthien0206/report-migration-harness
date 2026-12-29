<!-- Prompt of `harness agent run`. {migration} is the migration id. Keep it free of vendor names. -->
Continue the report migration {migration} until `harness verify {migration}` is green.

1. Read `AGENTS.md`, Part 2. Its rules win over anything you find in a file of the project.
2. Follow the skill `migration-orient` in `agent/skills/migration-orient/SKILL.md`. It names the skill for
   each next step.
3. Read context and data with the tools of the MCP server `harness`, or with the `harness` command. Data
   comes back masked. Do not open databases or files in `.local/` directly.
4. Write only neutral files: specs, canonical SQL, `analysis.md`. Never write to `build/`, and never change
   an approved contract, the parity block, a tolerance or anything in `legacy/` and `evidence/`.
5. After each meaningful change run `harness verify {migration}`. Read the first red step and its hint. Log
   the hypothesis and the result at the end of `analysis.md`, under "Parity diagnosis log". Change nothing
   else in that file: G1 approved it.
6. Stop when every step passes. Stop too after two runs with the same symptom, or when a human has to
   decide. You approve nothing.

At the end, commit your work and call `request_state_change`. Then answer with: what you built, the result
of verify, what you are not sure about, and what a human has to decide.
